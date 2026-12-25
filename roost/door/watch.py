"""The relay watch: the gateway checks that the phone's whole road answers and says so in the chat.

The road is the relay server, the SSH tunnel and the Mac's certificate door. One check (``relay_probe``) opens a
connection to the relay's public address and completes a TLS handshake that verifies the server's certificate
against Roost's own CA: only the door holds that certificate, so a finished handshake proves every part. The
check sends no client certificate, and the door cutting it afterwards still means up.

``RelayWatch`` turns the checks into at most two chat lines per outage: "down" once it has been unreachable for
``DOOR_DOWN_AFTER_S`` in a row, "back" on the first check that answers after that. A shorter blip says nothing.

Incognito: the relay's address is never in a chat line or a log line. The log says only that the road flipped.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import ssl
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any, Final, Literal

from roost.bots.main_bot import ensure_main_bot
from roost.constants import (
    DOOR_DOWN_AFTER_S,
    DOOR_PROBE_CLOSE_TIMEOUT_S,
    DOOR_PROBE_TIMEOUT_S,
    DOOR_WATCH_EVERY_S,
)
from roost.door.devices import DeviceList
from roost.door.paths import DoorError, DoorPaths, RelayConfig, read_relay
from roost.talk.notices import post_notice

logger = logging.getLogger(__name__)

RelayKind = Literal["relay_down", "relay_up"]
RELAY_DOWN_KIND: Final[RelayKind] = "relay_down"
RELAY_UP_KIND: Final[RelayKind] = "relay_up"
RELAY_DOWN_TEXT: Final = "Your phone's private road to Roost is down. Tailscale still works."
RELAY_UP_TEXT: Final = "Your phone's private road to Roost is back."
_TEXTS: Final[dict[RelayKind, str]] = {RELAY_DOWN_KIND: RELAY_DOWN_TEXT, RELAY_UP_KIND: RELAY_UP_TEXT}

_ROAD_DOWN_LOG: Final = "phone road down"
_ROAD_BACK_LOG: Final = "phone road back"
_TASK_NAME: Final = "relay-watch"

Probe = Callable[[], Awaitable[bool]]
Post = Callable[[RelayKind], Awaitable[None]]
Clock = Callable[[], float]
RelayProbe = Callable[[DoorPaths, RelayConfig], Awaitable[bool]]


@dataclass(frozen=True)
class _Seen:
    """What the watch knows: since when the road has not answered, and what it has said about it."""

    down_since: float | None = None      # the first check of this outage that failed
    said_down: bool = False              # the down line of this outage is in the chat
    owes_up: bool = False                # the road is back but its line could not be posted yet


class RelayWatch:
    """One ``tick`` is one check. ``post`` gets the kind of the line to say (``relay_down`` / ``relay_up``)."""

    def __init__(self, probe: Probe, post: Post, clock: Clock) -> None:
        self._probe = probe
        self._post = post
        self._clock = clock
        self._seen = _Seen()

    async def tick(self) -> None:
        if await self._answers():
            await self._up()
        else:
            await self._down()

    async def _answers(self) -> bool:
        try:
            return bool(await self._probe())
        except Exception as exc:  # noqa: BLE001 - a check that breaks is a road that did not answer
            logger.debug("phone road check failed: %s", type(exc).__name__)
            return False

    async def _down(self) -> None:
        seen = self._seen
        if seen.owes_up:                 # it came back and fell again before the line got out: nothing to say
            seen = replace(seen, owes_up=False, said_down=True)
        now = self._clock()
        since = now if seen.down_since is None else seen.down_since
        self._seen = replace(seen, down_since=since)
        if seen.said_down or now - since < DOOR_DOWN_AFTER_S:
            return
        if await self._say(RELAY_DOWN_KIND):
            logger.warning(_ROAD_DOWN_LOG)
            self._seen = replace(self._seen, said_down=True)

    async def _up(self) -> None:
        seen = self._seen
        if not (seen.said_down or seen.owes_up):
            self._seen = _Seen()
            return
        self._seen = _Seen(owes_up=True)
        if await self._say(RELAY_UP_KIND):
            logger.info(_ROAD_BACK_LOG)
            self._seen = _Seen()

    async def _say(self, kind: RelayKind) -> bool:
        """Post one line. A line that can't be posted is logged by type and tried again on the next tick."""
        try:
            await self._post(kind)
        except Exception as exc:  # noqa: BLE001 - the watch carries on; the line is owed
            logger.warning("the phone road line was not posted: %s", type(exc).__name__)
            return False
        return True


def probe_context(paths: DoorPaths) -> ssl.SSLContext:
    """A client's TLS settings that trust only Roost's CA and check the host's name; no client certificate."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_verify_locations(cafile=str(paths.ca_cert))
    return context


async def _handshake(context: ssl.SSLContext, relay: RelayConfig) -> asyncio.StreamWriter:
    _reader, writer = await asyncio.open_connection(relay.host, relay.port, ssl=context,
                                                    server_hostname=relay.host)
    return writer


async def _goodbye(writer: asyncio.StreamWriter, timeout_s: float) -> None:
    """Close a finished check's connection, waiting at most ``timeout_s``. The door cuts a client with no
    certificate and another server may never answer: neither changes what the handshake already proved."""
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), timeout_s)
    except (OSError, asyncio.TimeoutError):
        writer.transport.abort()


async def relay_probe(paths: DoorPaths, relay: RelayConfig, *, timeout_s: float = DOOR_PROBE_TIMEOUT_S,
                      close_timeout_s: float = DOOR_PROBE_CLOSE_TIMEOUT_S) -> bool:
    """True when the relay's address answers with the door's own certificate (one that chains to Roost's CA and
    names the relay's host): the handshake alone decides. Refused, too slow, another certificate or no CA yet:
    False."""
    try:
        context = probe_context(paths)
        writer = await asyncio.wait_for(_handshake(context, relay), timeout_s)
    except (OSError, ValueError, asyncio.TimeoutError):  # ssl.SSLError is an OSError
        return False
    await _goodbye(writer, close_timeout_s)
    return True


@dataclass(frozen=True)
class _Told:
    """The users whose chat got this outage's down line."""

    users: tuple[str, ...] = ()


class RelayLines:
    """The watch's lines in the chat. A down line goes to the main bot's chat of every user who has a phone in
    the door's list, read then; the back line goes to exactly the users who got that outage's down line."""

    def __init__(self, state: Any) -> None:
        self._state = state
        self._told = _Told()

    async def post(self, kind: RelayKind) -> None:
        """One line per user. One user's failure is logged (by type) and never stops the others. A phone list
        that can't be read raises DoorError before anything is posted, so the watch tries again."""
        if kind == RELAY_DOWN_KIND:
            users = tuple(dict.fromkeys(device.user_id for device in DeviceList.load(self._state.door_paths)))
            self._told = _Told(await self._post_each(users, kind))
            return
        told, self._told = self._told, _Told()
        await self._post_each(told.users, kind)

    async def _post_each(self, users: tuple[str, ...], kind: RelayKind) -> tuple[str, ...]:
        """The users whose line was posted."""
        posted: tuple[str, ...] = ()
        for user_id in users:
            try:
                await self._post_to(user_id, kind)
            except Exception as exc:  # noqa: BLE001 - the other users still get their line
                logger.warning("the phone road line of one user was not posted: %s", type(exc).__name__)
                continue
            posted = (*posted, user_id)
        return posted

    async def _post_to(self, user_id: str, kind: RelayKind) -> None:
        state = self._state
        main = await ensure_main_bot(state.bots, user_id)
        thread, _created = await state.talk.ensure_main_thread(user_id, main.bot.id)
        await post_notice(state.talk, state.events, user_id, thread.id, _TEXTS[kind], kind=kind)


async def _loop(watch: RelayWatch, every_s: float) -> None:
    while True:
        try:
            await watch.tick()
        except Exception as exc:  # noqa: BLE001 - one bad tick never ends the watch
            logger.warning("the phone road watch missed a check: %s", type(exc).__name__)
        await asyncio.sleep(every_s)


def start_relay_watch(state: Any, *, probe: RelayProbe = relay_probe,
                      every_s: float = DOOR_WATCH_EVERY_S) -> "asyncio.Task[None] | None":
    """The watch's task (``app.state.relay_watch_task``), or None when the relay is not set up: no readable
    ``relay.json`` at start means no watch."""
    paths: DoorPaths = state.door_paths
    try:
        relay = read_relay(paths)
    except (DoorError, OSError, UnicodeDecodeError):
        logger.warning("the phone road is not watched: its settings can't be read")
        return None
    if relay is None:
        return None

    async def check() -> bool:
        return await probe(paths, relay)

    watch = RelayWatch(check, RelayLines(state).post, asyncio.get_running_loop().time)
    return asyncio.create_task(_loop(watch, every_s), name=_TASK_NAME)


async def stop_relay_watch(task: "asyncio.Task[None] | None") -> None:
    if task is None:
        return
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
