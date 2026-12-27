"""Faster calls F1: the voice service sends a part as pieces while it is made, the gateway reads them as they come,
and a call's reply is ready to play from its first piece."""

from __future__ import annotations

import asyncio
import json
import threading
from array import array
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from roost.config import load_config
from roost.desk.signing import signed_headers
from roost.voice.calls import CallRegistry
from roost.voice.client import FakeVoice, VoiceClient, VoiceFailed, VoiceUnavailable
from roost.voice.constants import VOICE_LIVE_CACHE_PREFIX, VOICE_LIVE_TYPE, VoiceSettings
from roost.voice.pieces import END_FRAME, LENGTH_BYTES, frame, frame_length
from roost.voice.speak_ahead import SpeakAhead
from roost.voice.spoken import SpeechCache
from roost.voice.wav import WavError, encode_wav, read_wav
from roost.voice_host.app import create_app
from roost.voice_host.engine import FakeEngine

SECRET = "s" * 40
RATE = 24000
LOUD = array("h", [8000, -8000] * (RATE * 7 // 20)).tobytes()   # 0.7 s
QUIET = b"\x00\x00" * (RATE // 5)                               # 0.2 s
ONE, TWO = encode_wav(b"\x01\x00" * 160, RATE), encode_wav(b"\x02\x00" * 160, RATE)


class StreamEngine(FakeEngine):
    """Hands over the chunks it was given, then fails if told to."""

    def __init__(self, chunks: tuple[bytes, ...], fails: bool = False) -> None:
        super().__init__()
        self.chunks, self.fails = chunks, fails

    def speak_stream(self, text, speaker, instruct):
        self.spoken.append((text, speaker, instruct))
        for chunk in self.chunks:
            yield RATE, chunk
        if self.fails:
            raise RuntimeError("the model stopped")


def _ask(client):
    body = json.dumps({"text": "Hello there.", "speaker": "aiden", "tone": "calm"}).encode()
    return client.post("/speak-stream", content=body, headers=signed_headers(SECRET, "POST", "/speak-stream", body))


def _frames(raw: bytes) -> tuple[list[bytes], bool]:
    wavs, at = [], 0
    while at < len(raw):
        size = frame_length(raw[at:at + LENGTH_BYTES])
        at += LENGTH_BYTES
        if size == 0:
            return wavs, True
        wavs.append(raw[at:at + size])
        at += size
    return wavs, False


def test_the_service_sends_pieces_that_join_into_the_whole_sound():
    engine = StreamEngine((LOUD, QUIET, LOUD, QUIET))
    with TestClient(create_app(SECRET, engine, unload_loop=False)) as client:
        r = _ask(client)
    wavs, ended = _frames(r.content)
    assert r.status_code == 200 and ended and len(wavs) == 2
    assert b"".join(read_wav(w).data for w in wavs) == LOUD + QUIET + LOUD + QUIET


def test_the_stream_is_signed_and_checked():
    engine = StreamEngine((LOUD,))
    with TestClient(create_app(SECRET, engine, unload_loop=False)) as client:
        assert client.post("/speak-stream", content=b"{}").status_code == 401
        body = b'{"text": "", "speaker": "aiden", "tone": "calm"}'
        r = client.post("/speak-stream", content=body, headers=signed_headers(SECRET, "POST", "/speak-stream", body))
    assert r.status_code == 422 and engine.spoken == []


def test_a_model_that_fails_part_way_never_says_the_end():
    with TestClient(create_app(SECRET, StreamEngine((LOUD, QUIET, LOUD), fails=True), unload_loop=False)) as client:
        wavs, ended = _frames(_ask(client).content)
        assert len(wavs) == 1 and not ended
        assert client.get("/health", headers=signed_headers(SECRET, "GET", "/health", b"")).status_code == 200


def test_a_model_that_fails_at_once_is_an_error():
    with TestClient(create_app(SECRET, StreamEngine((), fails=True), unload_loop=False)) as client:
        assert _ask(client).status_code == 500


def _client(handler, clock=lambda: 0.0) -> VoiceClient:
    return VoiceClient(load_config(), transport=httpx.MockTransport(handler), clock=clock)


async def _all(pieces) -> list[bytes]:
    return [piece async for piece in pieces]


async def test_the_gateway_reads_the_pieces_however_the_bytes_arrive():
    raw = frame(ONE) + frame(TWO) + END_FRAME

    async def drip():
        for at in range(0, len(raw), 7):
            yield raw[at:at + 7]

    client = _client(lambda r: httpx.Response(200, content=drip()))
    assert await _all(client.speak_pieces("Hi.", "ryan", "calm")) == [ONE, TWO]


@pytest.mark.parametrize(("content", "error"), [
    (frame(ONE), VoiceFailed), (frame(ONE)[:-4], VoiceFailed), (frame(b"<html>") + END_FRAME, WavError),
    (b"\xff\xff\xff\xff", VoiceFailed)])
async def test_a_broken_stream_is_a_failure(content, error):
    with pytest.raises(error):
        await _all(_client(lambda r: httpx.Response(200, content=content)).speak_pieces("Hi.", "ryan", "calm"))


async def test_a_service_that_is_down_or_failing_is_named():
    def down(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(VoiceUnavailable):
        await _all(_client(down).speak_pieces("Hi.", "ryan", "calm"))
    with pytest.raises(VoiceFailed):
        await _all(_client(lambda r: httpx.Response(500)).speak_pieces("Hi.", "ryan", "calm"))


async def test_an_older_service_speaks_the_part_whole_and_is_remembered():
    asked, now = [], [0.0]

    def handler(request):
        asked.append(request.url.path)
        return httpx.Response(404) if request.url.path == "/speak-stream" else httpx.Response(200, content=ONE)

    client = _client(handler, clock=lambda: now[0])
    assert await _all(client.speak_pieces("Hi.", "ryan", "calm")) == [ONE]
    assert await _all(client.speak_pieces("Hi.", "ryan", "calm")) == [ONE]
    assert asked == ["/speak-stream", "/speak", "/speak"]
    now[0] = 301.0
    await _all(client.speak_pieces("Hi.", "ryan", "calm"))
    assert asked[-2:] == ["/speak-stream", "/speak"]


# --- a call's reply -------------------------------------------------------------------------------------------------

VOICE = VoiceSettings(speaker="serena", tone="calm", speed=1.0, read_aloud=False)


class PieceVoice(FakeVoice):
    """Hands over piece one, then waits for ``more`` before piece two."""

    def __init__(self) -> None:
        super().__init__()
        self.more, self.closed = asyncio.Event(), False

    async def speak_pieces(self, text, speaker, tone):
        self.engine.spoken.append((text, speaker, tone))
        try:
            yield ONE
            await self.more.wait()
            yield TWO
        finally:
            self.closed = True


def _world(voice):
    events: list[dict] = []

    async def publish(user_id, event):
        events.append(event)
        return 0

    async def get(user_id, bot_id):
        return SimpleNamespace(id=bot_id, voice=VOICE)

    calls, cache, lock = CallRegistry(clock=lambda: 0.0), SpeechCache(), asyncio.Lock()
    ahead = SpeakAhead(SimpleNamespace(publish=publish), SimpleNamespace(get=get), voice, cache, calls,
                       speak_lock_for=lambda uid: lock, clock=lambda: 0.0)
    calls.beat("u1", "t1", "b1")
    ahead.listen("u1", {"type": "message", "thread_id": "t1", "message": {
        "id": "m1", "role": "bot", "seq": 0, "kind": "text", "author_bot_id": "b1"}})
    return ahead, events, cache


def _say(ahead, text: str) -> None:
    ahead.listen("u1", {"type": "text_delta", "thread_id": "t1", "message_id": "m1", "delta": text})


def _parts(events) -> list[tuple[int, bool]]:
    return [(e["part"], e["done"]) for e in events if e["type"] == VOICE_LIVE_TYPE]


async def _until(check) -> None:
    async with asyncio.timeout(2):
        while not check():
            await asyncio.sleep(0)


async def test_the_first_piece_is_ready_while_the_sentence_is_still_being_made():
    voice = PieceVoice()
    ahead, events, cache = _world(voice)
    _say(ahead, "A long first sentence. Another. ")
    await _until(lambda: _parts(events) == [(0, False)])
    assert cache.get((f"{VOICE_LIVE_CACHE_PREFIX}m1", 0, "serena", "calm")) == ONE
    voice.more.set()
    await ahead.wait_idle()
    ahead.listen("u1", {"type": "message_done", "message_id": "m1"})
    await ahead.wait_idle()
    assert [words for words, _, _ in voice.engine.spoken] == ["A long first sentence.", "Another."]
    assert _parts(events) == [(0, False), (1, False), (2, False), (3, False), (3, True)]


async def test_cutting_the_bot_off_stops_the_voice_being_made():
    voice = PieceVoice()
    ahead, events, _ = _world(voice)
    _say(ahead, "A long first sentence. Another. ")
    await _until(lambda: _parts(events) == [(0, False)])
    ahead.interrupt("t1", "m1")
    voice.more.set()
    await ahead.wait_idle()
    assert voice.closed and len(voice.engine.spoken) == 1 and _parts(events) == [(0, False)]


async def test_a_call_never_leaves_its_pieces_for_read_aloud():
    ahead, _, cache = _world(FakeVoice())
    _say(ahead, "Hello there. ")
    await ahead.wait_idle()
    assert cache.get(("m1", 0, "serena", "calm")) is None


def test_a_listener_that_leaves_stops_the_model():
    """The service's job ends at the next chunk once nobody reads it (the generator behind the response is closed)."""
    from roost.voice_host.stream import PieceJob

    made, go = [], threading.Event()

    def chunks():
        for n in range(1000):
            made.append(n)
            yield RATE, LOUD + QUIET
            go.wait(1)

    async def run() -> None:
        job = PieceJob(chunks, asyncio.Lock())
        assert await job.first() is not None
        job.stop()
        go.set()
        await job.finished()

    asyncio.run(run())
    assert len(made) < 10


async def test_the_delay_is_logged_in_times_only(caplog):
    now = [10.0]
    ahead, _, _ = _world(FakeVoice())
    ahead._clock = lambda: now[0]
    now[0] = 12.5
    _say(ahead, "My secret plan. ")
    now[0] = 13.0
    with caplog.at_level("INFO", logger="roost.voice.timing"):
        await ahead.wait_idle()
    lines = [r.getMessage() for r in caplog.records if r.name == "roost.voice.timing"]
    assert lines == ["voice: a call's reply: first words after 12.5 s, first sound after 13.0 s"]
