"""The relay watch: one chat line when the phone's road has been down for a while, one when it is back."""

from __future__ import annotations

import asyncio
import logging
import socket
import ssl
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from roost.bots.main_bot import ensure_main_bot
from roost.bots.store import BotStore
from roost.config import load_config
from roost.constants import (
    DOOR_DOWN_AFTER_S,
    DOOR_PROBE_CLOSE_TIMEOUT_S,
    DOOR_PROBE_TIMEOUT_S,
    DOOR_WATCH_EVERY_S,
)
from roost.db.connection import init_db
from roost.door.certs import ensure_ca, issue_server_cert
from roost.door.devices import Device, DeviceList
from roost.door.paths import DoorPaths, RelayConfig, door_paths, write_relay
from roost.door.server import serve
from roost.door.watch import (
    RELAY_DOWN_KIND,
    RELAY_DOWN_TEXT,
    RELAY_UP_KIND,
    RELAY_UP_TEXT,
    RelayLines,
    RelayWatch,
    relay_probe,
    start_relay_watch,
    stop_relay_watch,
)
from roost.events.hub import EventHub
from roost.gateway.auth import register_user
from roost.talk.store import TalkStore

HOST = "127.0.0.1"
RELAY_NAME = "relay.example.net"
RELAY_IP = "203.0.113.7"
SHORT_TIMEOUT_S = 0.3
HELD_TIMEOUT_S = 3.0
WAIT_S = 10.0
FINGERPRINT = "ab" * 32


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Road:
    """A scripted probe and a post that keeps what it was told."""

    def __init__(self) -> None:
        self.up = True
        self.posted: list[str] = []
        self.post_fails = False

    async def probe(self) -> bool:
        return self.up

    async def post(self, kind: str) -> None:
        if self.post_fails:
            raise RuntimeError("no database")
        self.posted.append(kind)


async def _minutes(watch: RelayWatch, clock: Clock, minutes: int) -> None:
    for _ in range(minutes):
        clock.now += DOOR_WATCH_EVERY_S
        await watch.tick()


def _watch() -> tuple[RelayWatch, Road, Clock]:
    road, clock = Road(), Clock()
    return RelayWatch(road.probe, road.post, clock), road, clock


async def test_one_down_line_after_five_minutes_and_one_up_line() -> None:
    watch, road, clock = _watch()
    await watch.tick()
    road.up = False
    await watch.tick()                       # the first miss: the five minutes start here
    await _minutes(watch, clock, 4)
    assert road.posted == []                 # 240 s down: not yet
    await _minutes(watch, clock, 1)
    assert road.posted == [RELAY_DOWN_KIND]  # 300 s down
    await _minutes(watch, clock, 30)
    assert road.posted == [RELAY_DOWN_KIND]  # still down: said once
    road.up = True
    await _minutes(watch, clock, 1)
    assert road.posted == [RELAY_DOWN_KIND, RELAY_UP_KIND]
    await _minutes(watch, clock, 30)
    assert road.posted == [RELAY_DOWN_KIND, RELAY_UP_KIND]
    assert DOOR_DOWN_AFTER_S == 300 and DOOR_WATCH_EVERY_S == 60


async def test_a_short_blip_posts_nothing() -> None:
    watch, road, clock = _watch()
    road.up = False
    await watch.tick()
    await _minutes(watch, clock, 4)
    road.up = True
    await _minutes(watch, clock, 1)
    road.up = False                          # a new outage counts from its own start
    await _minutes(watch, clock, 4)
    road.up = True
    await _minutes(watch, clock, 3)
    assert road.posted == []


async def test_a_second_outage_is_said_again() -> None:
    watch, road, clock = _watch()
    for _ in range(2):
        road.up = False
        await watch.tick()
        await _minutes(watch, clock, 5)
        road.up = True
        await _minutes(watch, clock, 1)
    assert road.posted == [RELAY_DOWN_KIND, RELAY_UP_KIND, RELAY_DOWN_KIND, RELAY_UP_KIND]


async def test_a_probe_that_raises_counts_as_down() -> None:
    posted: list[str] = []
    clock = Clock()

    async def probe() -> bool:
        raise OSError("boom")

    async def post(kind: str) -> None:
        posted.append(kind)

    watch = RelayWatch(probe, post, clock)
    await watch.tick()
    await _minutes(watch, clock, 5)
    assert posted == [RELAY_DOWN_KIND]


async def test_a_line_that_could_not_be_posted_is_tried_again() -> None:
    watch, road, clock = _watch()
    road.up = False
    road.post_fails = True
    await watch.tick()
    await _minutes(watch, clock, 5)          # the down line fails: nothing raised, nothing said
    assert road.posted == []
    road.post_fails = False
    await _minutes(watch, clock, 1)
    assert road.posted == [RELAY_DOWN_KIND]
    road.up, road.post_fails = True, True
    await _minutes(watch, clock, 1)          # the up line fails
    road.post_fails = False
    await _minutes(watch, clock, 1)
    assert road.posted == [RELAY_DOWN_KIND, RELAY_UP_KIND]


async def test_the_log_says_only_that_the_road_flipped(caplog: pytest.LogCaptureFixture) -> None:
    watch, road, clock = _watch()
    with caplog.at_level(logging.INFO, logger="roost.door.watch"):
        road.up = False
        await watch.tick()
        await _minutes(watch, clock, 6)
        road.up = True
        await _minutes(watch, clock, 2)
    assert [(record.levelname, record.getMessage()) for record in caplog.records] == [
        ("WARNING", "phone road down"), ("INFO", "phone road back")]


def test_the_sentences_are_the_fixed_ones() -> None:
    assert RELAY_DOWN_TEXT == "Your phone's private road to Roost is down. Tailscale still works."
    assert RELAY_UP_TEXT == "Your phone's private road to Roost is back."
    assert (RELAY_DOWN_KIND, RELAY_UP_KIND) == ("relay_down", "relay_up")


# --- the probe: real TLS on 127.0.0.1 --------------------------------------------------------------------------


def _made_paths(root: Path, host: str = HOST) -> DoorPaths:
    paths = door_paths(root)
    ensure_ca(paths)
    issue_server_cert(paths, host)
    return paths


def _port(server: asyncio.Server) -> int:
    return server.sockets[0].getsockname()[1]


async def _door(paths: DoorPaths) -> asyncio.Server:
    """The real door (it wants a client certificate and cuts whoever has none), with no gateway behind it."""
    return await serve(paths, listen_port=0, upstream_port=1)


def _relay(port: int, host: str = HOST) -> RelayConfig:
    return RelayConfig(host=host, port=port, tunnel_port=2222, ssh_user="tunnel", unit="netfwd-3fa1")


@pytest.fixture
def paths(tmp_path: Path) -> DoorPaths:
    return _made_paths(tmp_path / "data")


@pytest.fixture
async def door(paths: DoorPaths) -> AsyncIterator[asyncio.Server]:
    server = await _door(paths)
    try:
        yield server
    finally:
        server.close()
        await server.wait_closed()


async def test_the_probe_checks_the_server_is_ours(paths: DoorPaths, door: asyncio.Server, tmp_path: Path) -> None:
    assert await relay_probe(paths, _relay(_port(door))) is True       # ours, though the door cuts us afterwards

    theirs = await _door(_made_paths(tmp_path / "other"))              # the same address, another CA
    try:
        assert await relay_probe(paths, _relay(_port(theirs))) is False
    finally:
        theirs.close()
        await theirs.wait_closed()


async def test_a_server_that_holds_the_connection_open_after_the_handshake_is_up(paths: DoorPaths) -> None:
    """Ours, and it never answers our goodbye: the handshake alone decides, well inside the timeout."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certfile=str(paths.server_cert), keyfile=str(paths.server_key))
    listener = socket.create_server((HOST, 0))
    release = threading.Event()

    def hold() -> None:
        conn, _addr = listener.accept()
        with context.wrap_socket(conn, server_side=True):       # the handshake, then silence
            release.wait(WAIT_S)

    thread = threading.Thread(target=hold, daemon=True)
    thread.start()
    try:
        started = asyncio.get_running_loop().time()
        up = await relay_probe(paths, _relay(listener.getsockname()[1]), timeout_s=HELD_TIMEOUT_S,
                               close_timeout_s=SHORT_TIMEOUT_S)
        took = asyncio.get_running_loop().time() - started
    finally:
        release.set()
        await asyncio.to_thread(thread.join, WAIT_S)
        listener.close()
    assert up is True and took < HELD_TIMEOUT_S
    assert DOOR_PROBE_CLOSE_TIMEOUT_S == 2


async def test_the_probe_checks_the_name_on_the_certificate(tmp_path: Path) -> None:
    named = _made_paths(tmp_path / "named", RELAY_NAME)                # our CA, but a certificate for another host
    server = await _door(named)
    try:
        assert await relay_probe(named, _relay(_port(server))) is False
    finally:
        server.close()
        await server.wait_closed()


async def test_a_plain_server_is_down(paths: DoorPaths) -> None:
    async def hello(_reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.write(b"HTTP/1.1 200 OK\r\n\r\n")
        writer.close()

    server = await asyncio.start_server(hello, HOST, 0)
    try:
        assert await relay_probe(paths, _relay(_port(server))) is False
    finally:
        server.close()
        await server.wait_closed()


async def test_a_refused_connection_is_down(paths: DoorPaths) -> None:
    server = await asyncio.start_server(lambda _r, _w: None, HOST, 0)
    port = _port(server)
    server.close()
    await server.wait_closed()
    assert await relay_probe(paths, _relay(port)) is False


async def test_a_silent_server_is_down_after_the_timeout(paths: DoorPaths) -> None:
    held: list[asyncio.StreamWriter] = []

    async def silent(_reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        held.append(writer)

    server = await asyncio.start_server(silent, HOST, 0)
    try:
        assert await relay_probe(paths, _relay(_port(server)), timeout_s=SHORT_TIMEOUT_S) is False
    finally:
        for writer in held:
            writer.close()
        server.close()
        await server.wait_closed()
    assert DOOR_PROBE_TIMEOUT_S == 10


async def test_no_ca_yet_is_down(tmp_path: Path, door: asyncio.Server) -> None:
    assert await relay_probe(door_paths(tmp_path / "empty"), _relay(_port(door))) is False


def test_the_probe_sends_no_client_certificate_and_checks_the_host(paths: DoorPaths) -> None:
    from roost.door.watch import probe_context

    context = probe_context(paths)
    assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname is True


# --- the line in the chat -------------------------------------------------------------------------------------


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


def _list_phone(paths: DoorPaths, user_id: str, device_id: str, mark: str) -> None:
    DeviceList.add(paths, Device(id=device_id, user_id=user_id, label="Phone · 11 Dec 2026",
                                 fingerprint=mark * 32, created_at="2026-12-11T10:00:00+00:00"))


def _state(cfg) -> SimpleNamespace:
    return SimpleNamespace(config=cfg, door_paths=door_paths(cfg.database_dir), bots=BotStore(cfg),
                           talk=TalkStore(cfg), events=EventHub(cfg))


async def _lines(state: SimpleNamespace, user_id: str) -> list[tuple[str, str, str]]:
    main = await ensure_main_bot(state.bots, user_id)
    thread = await state.talk.main_thread(user_id, main.bot.id)
    if thread is None:
        return []
    return [(m.role, m.kind, m.body) for m in await state.talk.list_messages(user_id, thread.id)]


async def test_the_line_goes_to_the_main_chat_of_each_user_with_a_phone(cfg) -> None:
    state = _state(cfg)
    alice = (await register_user(cfg, "alice", "pw-123456")).id
    bob = (await register_user(cfg, "bob", "pw-123456")).id
    _list_phone(state.door_paths, alice, "phone-a1", "ab")
    _list_phone(state.door_paths, alice, "phone-a2", "cd")       # two phones, one line
    lines = RelayLines(state)

    await lines.post(RELAY_DOWN_KIND)
    await lines.post(RELAY_UP_KIND)

    assert await _lines(state, alice) == [("system", "relay_down", RELAY_DOWN_TEXT),
                                          ("system", "relay_up", RELAY_UP_TEXT)]
    assert await _lines(state, bob) == []                        # no phone, no line


async def test_the_back_line_goes_only_to_who_got_the_down_line(cfg) -> None:
    state = _state(cfg)
    alice = (await register_user(cfg, "alice", "pw-123456")).id
    bob = (await register_user(cfg, "bob", "pw-123456")).id
    _list_phone(state.door_paths, alice, "phone-a1", "ab")
    lines = RelayLines(state)

    await lines.post(RELAY_DOWN_KIND)
    _list_phone(state.door_paths, bob, "phone-b1", "cd")         # added during the outage: never told "down"
    await lines.post(RELAY_UP_KIND)

    assert await _lines(state, alice) == [("system", "relay_down", RELAY_DOWN_TEXT),
                                          ("system", "relay_up", RELAY_UP_TEXT)]
    assert await _lines(state, bob) == []

    await lines.post(RELAY_UP_KIND)                              # nothing is owed any more
    assert len(await _lines(state, alice)) == 2


async def test_the_phone_list_is_read_at_each_down_line(cfg) -> None:
    state = _state(cfg)
    alice = (await register_user(cfg, "alice", "pw-123456")).id
    lines = RelayLines(state)
    await lines.post(RELAY_DOWN_KIND)                            # nobody has a phone yet
    _list_phone(state.door_paths, alice, "phone-a1", "ab")
    await lines.post(RELAY_UP_KIND)                              # nobody heard "down", nobody hears "back"
    assert await _lines(state, alice) == []
    await lines.post(RELAY_DOWN_KIND)                            # the next outage reads the list again
    await lines.post(RELAY_UP_KIND)
    assert await _lines(state, alice) == [("system", "relay_down", RELAY_DOWN_TEXT),
                                          ("system", "relay_up", RELAY_UP_TEXT)]


async def test_a_phone_of_nobody_does_not_stop_the_other_lines(cfg) -> None:
    state = _state(cfg)
    alice = (await register_user(cfg, "alice", "pw-123456")).id
    _list_phone(state.door_paths, "gone-user", "phone-x", "ef")
    _list_phone(state.door_paths, alice, "phone-a1", "ab")
    lines = RelayLines(state)
    await lines.post(RELAY_DOWN_KIND)
    await lines.post(RELAY_UP_KIND)
    assert await _lines(state, alice) == [("system", "relay_down", RELAY_DOWN_TEXT),
                                          ("system", "relay_up", RELAY_UP_TEXT)]
    assert await state.bots.list("gone-user") == []              # and nothing is made for nobody


# --- starting and stopping with the gateway ---------------------------------------------------------------------


async def test_no_relay_file_starts_no_watch(cfg) -> None:
    assert start_relay_watch(_state(cfg)) is None
    await stop_relay_watch(None)


async def test_a_broken_relay_file_starts_no_watch(cfg) -> None:
    state = _state(cfg)
    state.door_paths.root.mkdir(parents=True)
    state.door_paths.relay.write_text("{not json", encoding="utf-8")
    assert start_relay_watch(state) is None


async def test_a_relay_file_that_cant_be_opened_starts_no_watch(cfg) -> None:
    state = _state(cfg)
    state.door_paths.relay.mkdir(parents=True)                   # a directory where the file should be
    assert start_relay_watch(state) is None


async def test_a_relay_file_starts_the_watch_and_it_stops_cleanly(cfg) -> None:
    state = _state(cfg)
    write_relay(state.door_paths, RelayConfig(host=RELAY_IP, port=8443, tunnel_port=2222, ssh_user="tunnel", unit="netfwd-3fa1"))
    probed: list[RelayConfig] = []

    async def probe(_paths: DoorPaths, relay: RelayConfig) -> bool:
        probed.append(relay)
        return True

    task = start_relay_watch(state, probe=probe, every_s=0.01)
    assert task is not None
    for _ in range(100):
        if len(probed) >= 2:
            break
        await asyncio.sleep(0.01)
    await stop_relay_watch(task)
    assert task.done() and len(probed) >= 2 and probed[0].host == RELAY_IP


async def test_the_gateway_starts_no_watch_without_a_relay(cfg) -> None:
    from roost.gateway.app import create_app

    app = create_app(cfg)
    async with app.router.lifespan_context(app):
        assert app.state.relay_watch_task is None


async def test_the_gateway_runs_the_watch_while_a_relay_is_set_up(cfg) -> None:
    from roost.gateway.app import create_app

    write_relay(door_paths(cfg.database_dir), RelayConfig(host=HOST, port=1, tunnel_port=2222, ssh_user="tunnel", unit="netfwd-3fa1"))
    app = create_app(cfg)
    async with app.router.lifespan_context(app):
        task = app.state.relay_watch_task
        assert task is not None and not task.done()
    assert task.done()
