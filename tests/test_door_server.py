"""The certificate door: only a phone Roost issued a certificate to, and has not removed, reaches the gateway."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import resource
import ssl
import time
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12

from roost.door.certs import ensure_ca, issue_device_cert, issue_server_cert
from roost.door.devices import Device, DeviceList
from roost.door.paths import DoorError, DoorPaths, door_paths
from roost.door import __main__ as door_main
from roost.door import server as door_server
from roost.door.server import door_context, serve

HOST = "127.0.0.1"
USER = "u1"
WAIT_S = 5.0
SHORT_HANDSHAKE_S = 0.2
HELD_HANDSHAKE_S = 1.0
AT_ONCE_S = 0.4


@dataclass
class Upstream:
    """A stand-in for the gateway: echoes what it gets and counts who came."""

    server: asyncio.Server
    connections: list[int] = field(default_factory=list)

    @property
    def port(self) -> int:
        return self.server.sockets[0].getsockname()[1]


@dataclass(frozen=True)
class Phone:
    device_id: str
    context: ssl.SSLContext


def _port(server: asyncio.Server) -> int:
    return server.sockets[0].getsockname()[1]


async def _shut(writer: asyncio.StreamWriter) -> None:
    writer.close()
    with contextlib.suppress(OSError, TimeoutError):
        await writer.wait_closed()


@pytest.fixture
async def upstream() -> AsyncIterator[Upstream]:
    seen: list[int] = []

    async def echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        seen.append(1)
        try:
            while data := await reader.read(4096):
                writer.write(data)
                await writer.drain()
        finally:
            await _shut(writer)

    server = await asyncio.start_server(echo, HOST, 0)
    try:
        yield Upstream(server=server, connections=seen)
    finally:
        server.close()
        await server.wait_closed()


def _made_paths(root: Path) -> DoorPaths:
    paths = door_paths(root)
    ensure_ca(paths)
    issue_server_cert(paths, HOST)
    return paths


@pytest.fixture
def paths(tmp_path: Path) -> DoorPaths:
    return _made_paths(tmp_path / "data")


@pytest.fixture
async def door(paths: DoorPaths, upstream: Upstream) -> AsyncIterator[asyncio.Server]:
    server = await serve(paths, listen_port=0, upstream_port=upstream.port)
    try:
        yield server
    finally:
        server.close()
        await server.wait_closed()


def _client_context(ca_pem: Path) -> ssl.SSLContext:
    return ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=str(ca_pem))


def _phone(paths: DoorPaths, folder: Path, device_id: str, *, listed_in: DoorPaths | None = None) -> Phone:
    """Issue a phone's certificate, unpack its PKCS#12 into a temp PEM, and (unless told not to) list the phone."""
    issued = issue_device_cert(paths, device_id)
    key, cert, _ = pkcs12.load_key_and_certificates(issued.p12, issued.password.encode("ascii"))
    assert key is not None and cert is not None
    folder.mkdir(parents=True, exist_ok=True)
    pem = folder / f"{device_id}.pem"
    pem.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                          serialization.NoEncryption())
        + cert.public_bytes(serialization.Encoding.PEM)
    )
    context = _client_context(paths.ca_cert)
    context.load_cert_chain(str(pem))
    if listed_in is not None:
        DeviceList.add(listed_in, Device(id=device_id, user_id=USER, label="Phone · 11 Dec 2026",
                                         fingerprint=issued.fingerprint, created_at="2026-12-11T10:00:00+00:00"))
    return Phone(device_id=device_id, context=context)


async def _open(port: int, context: ssl.SSLContext) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    return await asyncio.wait_for(
        asyncio.open_connection(HOST, port, ssl=context, server_hostname=HOST), WAIT_S)


async def _echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, data: bytes) -> bytes:
    writer.write(data)
    await writer.drain()
    return await asyncio.wait_for(reader.readexactly(len(data)), WAIT_S)


async def _is_cut(port: int, context: ssl.SSLContext) -> bool:
    """True when the door gives this client nothing: a failed handshake, a reset, or a bare end of stream.

    With TLS 1.3 a client's handshake ends before the server has judged its certificate, so the cut may
    only show on the first read.
    """
    try:
        reader, writer = await _open(port, context)
    except (ssl.SSLError, ConnectionError):
        return True
    try:
        writer.write(b"ping")
        await writer.drain()
        return await asyncio.wait_for(reader.read(64), WAIT_S) == b""
    except (ssl.SSLError, ConnectionError):
        return True
    finally:
        await _shut(writer)


async def _settle() -> None:
    await asyncio.sleep(0.05)


async def test_an_issued_phone_reaches_the_upstream(door: asyncio.Server, paths: DoorPaths, upstream: Upstream,
                                                    tmp_path: Path) -> None:
    phone = _phone(paths, tmp_path / "phone", "0f3a9c1e7b2d4a55", listed_in=paths)
    reader, writer = await _open(_port(door), phone.context)
    try:
        assert await _echo(reader, writer, b"GET /api/health HTTP/1.1\r\n\r\n") == b"GET /api/health HTTP/1.1\r\n\r\n"
        big = bytes(range(256)) * 1024  # more than one copy chunk, both ways
        assert await _echo(reader, writer, big) == big
    finally:
        await _shut(writer)
    assert len(upstream.connections) == 1


async def test_the_upstream_closing_ends_the_phones_connection(paths: DoorPaths, tmp_path: Path) -> None:
    async def one_line(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(16)
        writer.write(b"bye")
        await writer.drain()
        await _shut(writer)

    gateway = await asyncio.start_server(one_line, HOST, 0)
    door = await serve(paths, listen_port=0, upstream_port=_port(gateway))
    phone = _phone(paths, tmp_path / "phone", "0f3a9c1e7b2d4a55", listed_in=paths)
    try:
        reader, writer = await _open(_port(door), phone.context)
        writer.write(b"hello")
        await writer.drain()
        assert await asyncio.wait_for(reader.read(), WAIT_S) == b"bye"  # everything sent, then a clean end
        await _shut(writer)
    finally:
        for server in (door, gateway):
            server.close()
            await server.wait_closed()


async def test_no_client_cert_is_cut_in_the_handshake(door: asyncio.Server, paths: DoorPaths,
                                                      upstream: Upstream) -> None:
    assert await _is_cut(_port(door), _client_context(paths.ca_cert)) is True
    await _settle()
    assert upstream.connections == []


async def test_a_cert_from_another_ca_is_cut(door: asyncio.Server, paths: DoorPaths, upstream: Upstream,
                                             tmp_path: Path) -> None:
    other = _made_paths(tmp_path / "other")
    stranger = _phone(other, tmp_path / "stranger", "0f3a9c1e7b2d4a55", listed_in=other)
    context = _client_context(paths.ca_cert)        # trusts the real door...
    context.load_cert_chain(str(tmp_path / "stranger" / f"{stranger.device_id}.pem"))  # ...but shows a stranger's cert
    assert await _is_cut(_port(door), context) is True
    await _settle()
    assert upstream.connections == []


async def test_an_issued_but_unlisted_phone_is_cut_with_nothing_written(
    door: asyncio.Server, paths: DoorPaths, upstream: Upstream, tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    phone = _phone(paths, tmp_path / "phone", "0f3a9c1e7b2d4a55")  # a real certificate, never listed
    with caplog.at_level(logging.INFO, logger="roost.door"):
        assert await _is_cut(_port(door), phone.context) is True
        await _settle()
    assert upstream.connections == []
    refusals = [r.getMessage() for r in caplog.records if "refused" in r.getMessage()]
    assert len(refusals) == 1
    assert "d-0f3a9c1e" not in refusals[0]  # a reason only: never a certificate field or fingerprint


async def test_a_removed_phone_is_cut_on_its_next_connection(door: asyncio.Server, paths: DoorPaths,
                                                             upstream: Upstream, tmp_path: Path) -> None:
    phone = _phone(paths, tmp_path / "phone", "0f3a9c1e7b2d4a55", listed_in=paths)
    reader, writer = await _open(_port(door), phone.context)
    try:
        assert await _echo(reader, writer, b"before") == b"before"
        assert DeviceList.remove(paths, USER, phone.device_id) is True

        assert await _is_cut(_port(door), phone.context) is True  # the next connection, at once
        await _settle()
        assert len(upstream.connections) == 1
        assert await _echo(reader, writer, b"still open") == b"still open"  # the open splice may finish
    finally:
        await _shut(writer)


async def test_a_half_written_device_list_keeps_the_last_good_phones(
    door: asyncio.Server, paths: DoorPaths, upstream: Upstream, tmp_path: Path,
) -> None:
    phone = _phone(paths, tmp_path / "phone", "0f3a9c1e7b2d4a55", listed_in=paths)
    reader, writer = await _open(_port(door), phone.context)
    assert await _echo(reader, writer, b"one") == b"one"
    await _shut(writer)

    paths.devices.write_text('{"devices": [{"id": "0f3a', encoding="utf-8")  # cut off mid-write

    reader, writer = await _open(_port(door), phone.context)
    try:
        assert await _echo(reader, writer, b"two") == b"two"
    finally:
        await _shut(writer)
    assert len(upstream.connections) == 2


async def test_a_silent_client_is_dropped_after_the_handshake_timeout(
    paths: DoorPaths, upstream: Upstream, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(door_server, "DOOR_HANDSHAKE_TIMEOUT_S", SHORT_HANDSHAKE_S)
    server = await serve(paths, listen_port=0, upstream_port=upstream.port)
    try:
        started = time.monotonic()
        reader, writer = await asyncio.open_connection(HOST, _port(server))  # plain TCP, and then nothing
        try:
            assert await asyncio.wait_for(reader.read(1), WAIT_S) == b""
        finally:
            await _shut(writer)
        assert SHORT_HANDSHAKE_S * 0.5 <= time.monotonic() - started < WAIT_S
    finally:
        server.close()
        await server.wait_closed()
    assert upstream.connections == []


async def _closed_at_once(port: int) -> bool:
    """True when a plain TCP client is dropped well before any handshake timeout could have run."""
    reader, writer = await asyncio.open_connection(HOST, port)
    try:
        return await asyncio.wait_for(reader.read(1), AT_ONCE_S) == b""
    except ConnectionError:
        return True
    except TimeoutError:
        return False
    finally:
        await _shut(writer)


async def test_a_full_door_closes_one_more_connection_at_once(
    paths: DoorPaths, upstream: Upstream, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(door_server, "DOOR_CONNECTIONS_MAX", 2)
    monkeypatch.setattr(door_server, "DOOR_HANDSHAKE_TIMEOUT_S", HELD_HANDSHAKE_S)
    server = await serve(paths, listen_port=0, upstream_port=upstream.port)
    phone = _phone(paths, tmp_path / "phone", "0f3a9c1e7b2d4a55", listed_in=paths)
    silent = [await asyncio.open_connection(HOST, _port(server)) for _ in range(2)]
    try:
        await _settle()
        assert await _closed_at_once(_port(server)) is True    # the third: no handshake, no waiting
        assert await _is_cut(_port(server), phone.context) is True  # a real phone too, while the door is full
        for reader, _ in silent:
            assert reader.at_eof() is False                     # the two inside are still held

        assert await asyncio.wait_for(silent[0][0].read(1), WAIT_S) == b""  # ...until their handshakes time out
        await _settle()
        reader, writer = await _open(_port(server), phone.context)
        try:
            assert await _echo(reader, writer, b"room again") == b"room again"
        finally:
            await _shut(writer)
    finally:
        for _, writer in silent:
            await _shut(writer)
        server.close()
        await server.wait_closed()


async def test_a_finished_connection_gives_its_slot_back(
    paths: DoorPaths, upstream: Upstream, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(door_server, "DOOR_CONNECTIONS_MAX", 1)
    server = await serve(paths, listen_port=0, upstream_port=upstream.port)
    listed = _phone(paths, tmp_path / "phone", "0f3a9c1e7b2d4a55", listed_in=paths)
    unlisted = _phone(paths, tmp_path / "other", "1a2b3c4d5e6f7a8b")
    try:
        for word in (b"one", b"two", b"three"):
            assert await _is_cut(_port(server), unlisted.context) is True  # a refusal frees its slot too
            await _settle()
            reader, writer = await _open(_port(server), listed.context)
            assert await _echo(reader, writer, word) == word
            await _shut(writer)
            await _settle()
    finally:
        server.close()
        await server.wait_closed()


async def test_a_gateway_that_is_down_ends_the_connection(paths: DoorPaths, tmp_path: Path,
                                                          caplog: pytest.LogCaptureFixture) -> None:
    gone = await asyncio.start_server(lambda r, w: None, HOST, 0)
    dead_port = _port(gone)
    gone.close()
    await gone.wait_closed()
    door = await serve(paths, listen_port=0, upstream_port=dead_port)
    phone = _phone(paths, tmp_path / "phone", "0f3a9c1e7b2d4a55", listed_in=paths)
    try:
        with caplog.at_level(logging.INFO, logger="roost.door"):
            assert await _is_cut(_port(door), phone.context) is True
            await _settle()
        assert any("gateway" in r.getMessage() for r in caplog.records)
    finally:
        door.close()
        await door.wait_closed()


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.20", "203.0.113.7", "::", "localhost", ""])
async def test_serve_refuses_a_non_loopback_host(paths: DoorPaths, host: str) -> None:
    with pytest.raises(ValueError):
        await serve(paths, listen_port=0, host=host)


def test_the_context_wants_a_certificate_and_modern_tls(paths: DoorPaths) -> None:
    context = door_context(paths)
    assert context.verify_mode is ssl.CERT_REQUIRED
    assert context.minimum_version is ssl.TLSVersion.TLSv1_3  # only Roost's own phone app comes here
    assert context.options & ssl.OP_NO_RENEGOTIATION
    assert context.protocol is ssl.PROTOCOL_TLS_SERVER


def test_a_door_with_no_certificate_says_so(tmp_path: Path) -> None:
    with pytest.raises(DoorError, match="relay setup"):
        door_context(door_paths(tmp_path / "empty"))


async def test_the_command_serves_and_says_where(paths: DoorPaths, upstream: Upstream,
                                                 caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="roost.door"):
        task = asyncio.create_task(door_main.run(paths, listen_port=0, upstream_port=upstream.port))
        for _ in range(100):
            if any("listening" in r.getMessage() for r in caplog.records):
                break
            await asyncio.sleep(0.01)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    lines = [r.getMessage() for r in caplog.records if "listening" in r.getMessage()]
    assert len(lines) == 1 and "127.0.0.1:" in lines[0]


@pytest.fixture
def door_log_level() -> Iterator[None]:
    """`main` turns the door's logger up to INFO; put it back for the tests that follow."""
    door_logger = logging.getLogger("roost.door")
    before = door_logger.level
    try:
        yield
    finally:
        door_logger.setLevel(before)


@pytest.mark.usefixtures("door_log_level")
def test_the_command_reads_the_data_dir_from_the_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    served: list[DoorPaths] = []

    async def fake_run(paths: DoorPaths) -> None:
        served.append(paths)

    monkeypatch.setattr(door_main, "load_config",
                        lambda: SimpleNamespace(database_dir=tmp_path / "data", log_level="WARNING"))
    monkeypatch.setattr(door_main, "install_process_log", lambda *args, **kwargs: None)
    monkeypatch.setattr(door_main, "run", fake_run)
    raised: list[int] = []
    monkeypatch.setattr(door_main, "raise_file_limit", lambda: raised.append(1))
    assert door_main.main(["serve"]) == 0
    assert served == [door_paths(tmp_path / "data")]
    assert raised == [1]  # the open-files limit is raised before the door starts


@pytest.mark.usefixtures("door_log_level")
def test_the_command_without_a_certificate_fails_in_plain_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(door_main, "load_config",
                        lambda: SimpleNamespace(database_dir=tmp_path / "data", log_level="WARNING"))
    monkeypatch.setattr(door_main, "install_process_log", lambda *args, **kwargs: None)
    monkeypatch.setattr(door_main, "raise_file_limit", lambda: None)
    assert door_main.main(["serve"]) == 1
    assert "relay setup" in capsys.readouterr().err


def test_the_command_needs_a_subcommand() -> None:
    with pytest.raises(SystemExit):
        door_main.main([])


@pytest.mark.parametrize(("limits", "expected"), [
    ((256, 10240), [(4096, 10240)]),                                  # raised to the target
    ((256, 1024), [(1024, 1024)]),                                    # ...or to a lower hard limit
    ((256, resource.RLIM_INFINITY), [(4096, resource.RLIM_INFINITY)]),
    ((8192, 10240), []),                                              # already higher: left alone
    ((resource.RLIM_INFINITY, resource.RLIM_INFINITY), []),
])
def test_the_open_files_limit_is_raised_to_the_target(
    monkeypatch: pytest.MonkeyPatch, limits: tuple[int, int], expected: list[tuple[int, int]],
) -> None:
    calls: list[tuple[int, int]] = []
    monkeypatch.setattr(door_main.resource, "getrlimit", lambda which: limits)
    monkeypatch.setattr(door_main.resource, "setrlimit", lambda which, value: calls.append(value))
    door_main.raise_file_limit()
    assert calls == expected


def test_a_limit_that_cannot_be_raised_is_logged_and_the_door_carries_on(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    def refuse(which: int, value: tuple[int, int]) -> None:
        raise ValueError("not allowed")

    monkeypatch.setattr(door_main.resource, "getrlimit", lambda which: (256, 10240))
    monkeypatch.setattr(door_main.resource, "setrlimit", refuse)
    with caplog.at_level(logging.WARNING, logger="roost.door"):
        door_main.raise_file_limit()
    assert any("open-files limit" in r.getMessage() for r in caplog.records)
