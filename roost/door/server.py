"""The certificate door: a TLS listener on loopback in front of the gateway.

A phone's connection comes in through the relay's tunnel, so here it is just
a TCP connection on 127.0.0.1. The door ends TLS, wants a certificate its own
CA signed, and then checks that certificate's fingerprint against the device
list, read again for every connection: a removed phone is refused on its
next connection, while a connection already open may finish. Only then are
the bytes copied to and from the gateway. The door's own certificate, key and
CA are read once, at start.

Strangers can reach the listener too, so the door holds at most
``DOOR_CONNECTIONS_MAX`` connections, counted from accept until the
connection ends: one more is closed at once, before any handshake. A failed
handshake is not logged, on purpose, so a stranger can't fill the log; only
the door's own refusals are.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import logging
import ssl
from dataclasses import dataclass, field

from roost.constants import (
    DOOR_CONNECTIONS_MAX,
    DOOR_COPY_CHUNK_BYTES,
    DOOR_HANDSHAKE_TIMEOUT_S,
    DOOR_PORT,
    DOOR_SHUTDOWN_TIMEOUT_S,
    DOOR_UPSTREAM_CONNECT_TIMEOUT_S,
    GATEWAY_PORT,
)
from roost.door.certs import fingerprint_of
from roost.door.devices import allowed_fingerprints
from roost.door.paths import DoorError, DoorPaths

logger = logging.getLogger(__name__)

_LOOPBACK = "127.0.0.1"
_NO_CERTIFICATE = "no certificate"
_NOT_LISTED = "a certificate that is not in the list of phones"
_GATEWAY_DOWN = "the gateway did not answer"


def door_context(paths: DoorPaths) -> ssl.SSLContext:
    """The door's TLS settings: TLS 1.3 only (only Roost's own phone app comes here), its own certificate,
    and a client certificate from its CA."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.options |= ssl.OP_NO_RENEGOTIATION
    context.verify_mode = ssl.CERT_REQUIRED
    try:
        context.load_cert_chain(certfile=str(paths.server_cert), keyfile=str(paths.server_key))
        context.load_verify_locations(cafile=str(paths.ca_cert))
    except (OSError, ValueError) as exc:  # ssl.SSLError is an OSError
        raise DoorError("The door has no certificate it can read yet. Run the relay setup first.") from exc
    return context


def _require_loopback(host: str) -> None:
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        raise ValueError("The door listens on a loopback address only.")


def _refusal(writer: asyncio.StreamWriter, paths: DoorPaths) -> str | None:
    """Why this client may not come in, or None when its certificate is one of the listed phones'."""
    ssl_object = writer.get_extra_info("ssl_object")
    der = ssl_object.getpeercert(binary_form=True) if ssl_object is not None else None
    if not der:
        return _NO_CERTIFICATE
    if fingerprint_of(der) not in allowed_fingerprints(paths):
        return _NOT_LISTED
    return None


def _cut(writer: asyncio.StreamWriter, reason: str) -> None:
    """Drop a client at once, with nothing written to it. The log line holds the reason only."""
    logger.info("door: refused a connection: %s", reason)
    writer.transport.abort()


async def _close(writer: asyncio.StreamWriter) -> None:
    writer.close()
    with contextlib.suppress(OSError, TimeoutError):  # the other side may already be gone
        await writer.wait_closed()


async def _copy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Copy one way until the reading side ends or either side breaks."""
    with contextlib.suppress(OSError):  # a reset or a TLS error ends the copy like a close does
        while data := await reader.read(DOOR_COPY_CHUNK_BYTES):
            writer.write(data)
            await writer.drain()


async def _splice(phone: tuple[asyncio.StreamReader, asyncio.StreamWriter],
                  gateway: tuple[asyncio.StreamReader, asyncio.StreamWriter]) -> None:
    """Copy both ways until either side closes."""
    tasks = [asyncio.create_task(_copy(phone[0], gateway[1])), asyncio.create_task(_copy(gateway[0], phone[1]))]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _to_gateway(upstream_port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter] | None:
    try:
        return await asyncio.wait_for(asyncio.open_connection(_LOOPBACK, upstream_port),
                                      DOOR_UPSTREAM_CONNECT_TIMEOUT_S)
    except (OSError, TimeoutError):
        return None


async def _handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, paths: DoorPaths,
                  upstream_port: int) -> None:
    reason = _refusal(writer, paths)
    if reason is not None:
        _cut(writer, reason)
        return
    gateway = await _to_gateway(upstream_port)
    if gateway is None:
        _cut(writer, _GATEWAY_DOWN)
        return
    try:
        await _splice((reader, writer), gateway)
    finally:
        await asyncio.gather(_close(gateway[1]), _close(writer))


class _Slots:
    """How many connections the door holds now. Only the event loop's thread touches it."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._held = 0

    def take(self) -> bool:
        if self._held >= self._limit:
            return False
        self._held += 1
        return True

    def give_back(self) -> None:
        self._held -= 1


@dataclass(frozen=True)
class _Door:
    """What every connection of one running door shares."""

    paths: DoorPaths
    context: ssl.SSLContext
    upstream_port: int
    handshake_timeout_s: float
    slots: _Slots
    tasks: set[asyncio.Task[None]] = field(default_factory=set)


async def _handshake(door: _Door, transport: asyncio.Transport,
                     ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter] | None:
    """Do the TLS handshake on an accepted connection. None when it failed or took too long (not logged)."""
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(loop=loop)
    protocol = asyncio.StreamReaderProtocol(reader, loop=loop)
    try:
        tls = await loop.start_tls(
            transport, protocol, door.context, server_side=True,
            ssl_handshake_timeout=door.handshake_timeout_s, ssl_shutdown_timeout=DOOR_SHUTDOWN_TIMEOUT_S,
        )
    except (OSError, TimeoutError):  # ssl.SSLError is an OSError; start_tls has closed the connection
        return None
    if tls is None:  # the client left during the handshake
        return None
    protocol.connection_made(tls)
    return reader, asyncio.StreamWriter(tls, protocol, reader, loop)


async def _connection(door: _Door, transport: asyncio.Transport) -> None:
    """One accepted connection from its handshake to its end; its slot is given back whatever happens."""
    try:
        streams = await _handshake(door, transport)
        if streams is not None:
            await _handle(*streams, door.paths, door.upstream_port)
    finally:
        transport.abort()  # nothing is left open, whichever way this ended
        door.slots.give_back()


class _Accepted(asyncio.Protocol):
    """A connection just accepted: over the limit it is closed at once, else its handshake starts."""

    def __init__(self, door: _Door) -> None:
        self._door = door

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        assert isinstance(transport, asyncio.Transport)
        if not self._door.slots.take():
            transport.abort()
            return
        transport.pause_reading()  # the client's first bytes wait for the TLS layer
        task = asyncio.get_running_loop().create_task(_connection(self._door, transport))
        self._door.tasks.add(task)
        task.add_done_callback(self._door.tasks.discard)


async def serve(paths: DoorPaths, *, listen_port: int = DOOR_PORT, upstream_port: int = GATEWAY_PORT,
                host: str = _LOOPBACK) -> asyncio.Server:
    """Start the door. Raises ValueError for a host that is not loopback, DoorError with no certificate."""
    _require_loopback(host)
    door = _Door(paths=paths, context=door_context(paths), upstream_port=upstream_port,
                 handshake_timeout_s=DOOR_HANDSHAKE_TIMEOUT_S, slots=_Slots(DOOR_CONNECTIONS_MAX))
    return await asyncio.get_running_loop().create_server(lambda: _Accepted(door), host, listen_port)
