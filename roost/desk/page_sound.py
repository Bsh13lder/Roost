"""The sound a page's own play button starts, read inside the bot's browser (hear_voice, 2026-12-26).

WhatsApp Web keeps a voice message sealed until its play button is pressed, then plays it from a ``blob:`` in an
audio player that is not on the page (``new Audio()``). So: note the players there are (``Runtime.queryObjects``
finds them wherever the page keeps them), press the button as a user would, find the player that just started,
pause it, and decode its file in an **isolated world** the page's script can't touch. The browser's sandbox does the
decoding, so no audio library reads a stranger's file here, and what comes back is plain 16 kHz mono samples.

What the page answers is never trusted: only a sound of the page's own origin is read, its size is capped before it
is decoded, its length after, and every answer's shape is checked. Nothing is written to any disk or log."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from roost.constants import (
    CU_BLOB_B64_CHUNK, CU_HEAR_FILE_MAX_BYTES, CU_HEAR_MAX_S, CU_HEAR_RATE, CU_HEAR_START_POLL_S,
    CU_HEAR_START_POLLS,
)
from roost.desk.blob_fetch import isolated_context, page_origin
from roost.desk.cdp import CdpReplyError
from roost.desk.page_fetch import FetchFailed
from roost.desk.page_geometry import CdpSender

SOUND_WORLD = "roost-sound"
_GROUP = "roost-sound"
_SAMPLE_BYTES = 2
_REFUSED = "the browser refused to read it"
_UNREADABLE = "the page could not read the sound"
_OFF_PAGE = "the sound is not this page's own"

# The prototype itself is among the objects found: reading ``paused`` on it throws, so it is left out.
_PLAYERS = "this.filter(a => { try { void a.paused; return true; } catch (e) { return false; } })"
_STATES = f"""function() {{ return {_PLAYERS}.map(a => ({{
  src: String(a.currentSrc || a.src || ""), live: !a.paused && !a.ended, ended: a.ended === true}})); }}"""
_PAUSE = f"function() {{ {_PLAYERS}.forEach(a => {{ if (!a.paused) a.pause(); }}); }}"
_PRESS = "function() { this.click(); }"

# Page-side, in the isolated world: the file's size is checked before it is decoded, and the samples are cut at the cap.
_DECODE = """(async () => {{
  try {{
    const blob = await (await fetch({url})).blob();
    if (blob.size > {max_bytes}) return {{tooBig: true}};
    const context = new OfflineAudioContext(1, 1, {rate});
    const sound = await context.decodeAudioData(await blob.arrayBuffer());
    const count = Math.min(sound.length, {max_s} * {rate});
    const samples = new Int16Array(count);
    const channels = Array.from({{length: sound.numberOfChannels}}, (_, i) => sound.getChannelData(i));
    for (let i = 0; i < count; i++) {{
      let sum = 0;
      for (const channel of channels) sum += channel[i];
      samples[i] = Math.max(-1, Math.min(1, sum / channels.length)) * 32767;
    }}
    const bytes = new Uint8Array(samples.buffer);
    let text = "";
    for (let i = 0; i < bytes.length; i += {chunk}) {{
      text += String.fromCharCode.apply(null, bytes.subarray(i, i + {chunk}));
    }}
    return {{data: btoa(text), seconds: sound.duration}};
  }} catch (e) {{ return {{failed: true}}; }}
}})()"""

Sleep = Callable[[float], Awaitable[None]]


class NoSound(Exception):
    """The button was pressed and nothing started to play."""


@dataclass(frozen=True)
class PageSound:
    pcm: bytes        # 16-bit mono samples, at most ``CU_HEAR_MAX_S`` of them
    rate: int
    seconds: float    # how long the whole sound is


@dataclass(frozen=True)
class _Player:
    src: str
    live: bool
    ended: bool


def _players(value: object) -> tuple[_Player, ...]:
    """The page's answer as players; anything off the shape is left out."""
    if not isinstance(value, list):
        return ()
    return tuple(_Player(one["src"], one.get("live") is True, one.get("ended") is True)
                 for one in value if isinstance(one, dict) and isinstance(one.get("src"), str))


def _started(before: tuple[_Player, ...], now: tuple[_Player, ...]) -> _Player | None:
    """The player that began since the press: playing now, or played to its end already (a very short message)."""
    was_live = {p.src for p in before if p.live}
    had_ended = {p.src for p in before if p.ended}
    return next((p for p in now if p.live and p.src not in was_live), None) or next(
        (p for p in now if p.ended and p.src not in had_ended and p.src not in was_live), None)


class _Page:
    def __init__(self, client: CdpSender, session_id: str) -> None:
        self._client, self._sid = client, session_id

    async def send(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        reply = await self._client.send(method, params, session_id=self._sid)
        result = reply.get("result")
        return result if isinstance(result, dict) else {}

    async def _players_object(self) -> str:
        """Every audio and video player the page has made, on the page or not."""
        proto = await self.send("Runtime.evaluate", {"expression": "HTMLMediaElement.prototype",
                                                     "objectGroup": _GROUP})
        object_id = (proto.get("result") or {}).get("objectId")
        if not isinstance(object_id, str):
            raise FetchFailed(_REFUSED)
        found = await self.send("Runtime.queryObjects", {"prototypeObjectId": object_id, "objectGroup": _GROUP})
        players = (found.get("objects") or {}).get("objectId")
        if not isinstance(players, str):
            raise FetchFailed(_REFUSED)
        return players

    async def players(self) -> tuple[_Player, ...]:
        reply = await self.send("Runtime.callFunctionOn", {
            "objectId": await self._players_object(), "functionDeclaration": _STATES, "returnByValue": True})
        return _players((reply.get("result") or {}).get("value"))

    async def pause(self) -> None:
        await self.send("Runtime.callFunctionOn", {
            "objectId": await self._players_object(), "functionDeclaration": _PAUSE})

    async def press(self, node_id: int, context_id: int) -> None:
        node = await self.send("DOM.resolveNode", {"backendNodeId": node_id, "executionContextId": context_id,
                                                   "objectGroup": _GROUP})
        object_id = (node.get("object") or {}).get("objectId")
        if not isinstance(object_id, str):
            raise FetchFailed(_REFUSED)
        await self.send("Runtime.callFunctionOn", {"objectId": object_id, "functionDeclaration": _PRESS,
                                                   "userGesture": True})

    async def decode(self, src: str, context_id: int) -> PageSound:
        expression = _DECODE.format(url=json.dumps(src), max_bytes=CU_HEAR_FILE_MAX_BYTES, max_s=CU_HEAR_MAX_S,
                                    rate=CU_HEAR_RATE, chunk=CU_BLOB_B64_CHUNK)
        reply = await self.send("Runtime.evaluate", {"expression": expression, "contextId": context_id,
                                                     "awaitPromise": True, "returnByValue": True})
        return _sound((reply.get("result") or {}).get("value"))


def _sound(value: object) -> PageSound:
    data, seconds = (value.get("data"), value.get("seconds")) if isinstance(value, dict) else (None, None)
    if not isinstance(data, str) or isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise FetchFailed(_UNREADABLE)
    most = CU_HEAR_MAX_S * CU_HEAR_RATE * _SAMPLE_BYTES
    if len(data) > 4 * (most // 3 + 1):
        raise FetchFailed(_UNREADABLE)
    try:
        pcm = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise FetchFailed(_UNREADABLE) from exc
    if len(pcm) % _SAMPLE_BYTES:
        raise FetchFailed(_UNREADABLE)
    return PageSound(pcm, CU_HEAR_RATE, float(seconds))


async def _wait_started(page: _Page, before: tuple[_Player, ...], sleep: Sleep) -> _Player:
    for _ in range(CU_HEAR_START_POLLS):
        found = _started(before, await page.players())
        if found is not None:
            return found
        await sleep(CU_HEAR_START_POLL_S)
    raise NoSound


async def read_sound(client: CdpSender, session_id: str, node_id: int, page_url: str, *,
                     sleep: Sleep = asyncio.sleep) -> PageSound:
    """Press the play button ``node_id`` in the page at ``page_url`` and read the sound that starts. ``NoSound``
    when none does; ``FetchFailed`` when it can't be read."""
    page = _Page(client, session_id)
    try:
        context_id = await isolated_context(client, session_id, SOUND_WORLD)
        before = await page.players()
        await page.press(node_id, context_id)
        started = await _wait_started(page, before, sleep)
        await page.pause()
        if not page_origin(page_url) or page_origin(started.src) != page_origin(page_url):
            raise FetchFailed(_OFF_PAGE)
        return await page.decode(started.src, context_id)
    except CdpReplyError as exc:
        raise FetchFailed(_REFUSED) from exc
    finally:
        await _release(client, session_id)


async def _release(client: CdpSender, session_id: str) -> None:
    try:
        await client.send("Runtime.releaseObjectGroup", {"objectGroup": _GROUP}, session_id=session_id)
    except CdpReplyError:
        return    # the page went away, and its objects with it
