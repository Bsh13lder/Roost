"""hear_voice: a bot listens to a voice message on a page (owner, 2026-12-26, "why bots can't hear on WhatsApp").
The page's own play button is pressed, the sound is read inside the page and paused, and its words come back as
outside content. Georgian goes to a model of its own."""

from __future__ import annotations

import base64
import html
import math
import struct
from dataclasses import replace
from typing import Any

import pytest

from roost.computer_use.commit_words import commit_class
from roost.computer_use.hear_texts import (
    HEAR_ASK_FIRST_TEXT, HEAR_CUT_NOTE, HEAR_EMPTY_TEXT, HEAR_FAILED_TEXT, HEAR_GEORGIAN_NOTE,
    HEAR_MAYBE_GEORGIAN_NOTE, HEAR_NO_SOUND_TEXT, HEAR_NOT_PLAY_TEXT, HEAR_OFF_TEXT, HEAR_TEXT_CUT_NOTE,
)
from roost.computer_use.runner_hear import is_play_button
from roost.approvals.models import ApprovalState
from roost.config import load_config
from roost.constants import CU_HEAR_MAX_S, CU_HEAR_RATE, CU_TOOLS
from roost.db.connection import init_db
from roost.desk.cdp import CdpReplyError
from roost.desk.fake_cu import FakeScreenState, fake_target, script
from roost.desk.page_fetch import FetchFailed
from roost.desk.page_sound import NoSound, PageSound, read_sound
from roost.talk.gate import GateContext
from roost.voice.client import FakeVoice, VoiceClient
from roost.voice.constants import GEORGIAN, VOICE_HEAR_TIMEOUT_S, VOICE_SERVICE_TIMEOUT_S
from roost.voice.cuts import cut_quiet
from roost.voice.ears import Ears
from roost.voice.envelope import EnvelopeError, HearHint, pack_hear, unpack_hear
from roost.voice.wav import encode_wav, read_wav

from cu_run_helpers import make_cu_rig, step

CHAT = "https://chats.example/"
PLAY = "Play voice message"
BLOB = "blob:https://chats.example/5b1c0f3e"
MESSAGE = "On chats.example answer the voice message"


def tone(seconds: float, *, rate: int = CU_HEAR_RATE, level: int = 9000) -> bytes:
    return b"".join(struct.pack("<h", int(level * math.sin(i / 5))) for i in range(int(seconds * rate)))


def quiet(seconds: float, *, rate: int = CU_HEAR_RATE) -> bytes:
    return b"\x00\x00" * int(seconds * rate)


@pytest.fixture
async def cfg():
    config = load_config()
    await init_db(config)
    return config


# -- cutting at a quiet place -----------------------------------------------------------------------------------


def test_a_short_sound_is_one_piece():
    pcm = tone(3)
    assert cut_quiet(pcm, CU_HEAR_RATE, 16) == (pcm,)


def test_a_long_sound_is_cut_where_it_is_quiet_and_nothing_is_lost():
    pcm = tone(12) + quiet(0.6) + tone(12)
    first, second = cut_quiet(pcm, CU_HEAR_RATE, 16)
    assert first + second == pcm
    assert 12.0 <= len(first) / 2 / CU_HEAR_RATE <= 12.6


def test_a_sound_with_no_quiet_place_is_still_cut_under_the_limit():
    pcm = tone(40)
    pieces = cut_quiet(pcm, CU_HEAR_RATE, 16)
    assert b"".join(pieces) == pcm and all(len(p) / 2 / CU_HEAR_RATE <= 16 for p in pieces)


# -- the voice service's side -----------------------------------------------------------------------------------


def test_georgian_travels_in_the_envelope_and_nothing_unknown_does():
    hint, wav = unpack_hear(pack_hear(HearHint(language=GEORGIAN), b"RIFF"))
    assert hint.language == GEORGIAN and wav == b"RIFF"
    with pytest.raises(EnvelopeError):
        unpack_hear(pack_hear(HearHint(language="Klingon"), b"RIFF"))


async def test_georgian_waits_as_long_as_a_model_load_takes(cfg, monkeypatch):
    waits: list[float] = []

    class _Reply:
        def json(self) -> dict[str, str]:
            return {"text": "ok"}

    async def call(method, path, body, timeout_s, content_type=""):
        waits.append(timeout_s)
        return _Reply()

    client = VoiceClient(cfg)
    client._warm_seen = True
    monkeypatch.setattr(client, "_call", call)
    await client.transcribe(b"x", HearHint(language="Spanish"))
    await client.transcribe(b"x", HearHint(language=GEORGIAN))
    assert waits == [VOICE_HEAR_TIMEOUT_S, VOICE_SERVICE_TIMEOUT_S]


class _Hints:
    async def for_bot(self, user_id: str, bot_id: str, **_: Any) -> HearHint:
        return HearHint(terms=("Nino",), language="English")


async def test_ears_hear_every_piece_with_the_names_and_the_language_asked_for():
    voice = FakeVoice()
    text = await Ears(voice, _Hints()).words("u", "b", tone(20) + quiet(1) + tone(20), CU_HEAR_RATE, "Spanish")
    assert text == f"{voice.engine.heard} {voice.engine.heard}"
    assert {(h.terms, h.language) for h in voice.engine.hints} == {(("Nino",), "Spanish")}


async def test_ears_never_use_your_own_voice_language_for_someone_elses_message():
    voice = FakeVoice()
    await Ears(voice, _Hints()).words("u", "b", tone(2), CU_HEAR_RATE, None)
    assert voice.engine.hints[0].language is None


# -- reading the sound inside the page --------------------------------------------------------------------------


def _media(src: str, *, live: bool = False, ended: bool = False) -> dict[str, Any]:
    return {"src": src, "live": live, "ended": ended}


class _Cdp:
    """Answers the calls ``read_sound`` makes; ``states`` are what the page's players say, one per look."""

    def __init__(self, states: list[Any], decoded: Any = None, *, refuse: str = "") -> None:
        self.states, self.decoded, self.refuse = states, decoded, refuse
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def send(self, method: str, params: dict[str, Any] | None = None, session_id: str | None = None) -> dict:
        params = params or {}
        self.calls.append((method, params))
        if method == self.refuse:
            raise CdpReplyError("refused")
        return {"result": self._result(method, params)}

    def _result(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "Page.getFrameTree":
            return {"frameTree": {"frame": {"id": "F1"}}}
        if method == "Page.createIsolatedWorld":
            return {"executionContextId": 7}
        if method == "DOM.resolveNode":
            return {"object": {"objectId": "button"}}
        if method == "Runtime.queryObjects":
            return {"objects": {"objectId": "players"}}
        if method == "Runtime.evaluate":
            if "contextId" in params:
                return {"result": {"value": self.decoded}}
            return {"result": {"objectId": "proto"}}
        if method == "Runtime.callFunctionOn" and params["objectId"] == "players" and params.get("returnByValue"):
            value = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            return {"result": {"value": value}}
        return {}

    def functions(self) -> list[str]:
        return [p["objectId"] for m, p in self.calls if m == "Runtime.callFunctionOn"]


async def _no_wait(_: float) -> None:
    return None


def _decoded(pcm: bytes, seconds: float) -> dict[str, Any]:
    return {"data": base64.b64encode(pcm).decode(), "seconds": seconds}


async def _read(client: _Cdp) -> PageSound:
    return await read_sound(client, "S1", 42, CHAT, sleep=_no_wait)


async def test_the_sound_that_starts_is_read_and_paused():
    old = _media("blob:https://chats.example/old")
    client = _Cdp([[old], [old], [old, _media(BLOB, live=True)]], _decoded(tone(1), 1.0))
    sound = await _read(client)
    assert sound == PageSound(tone(1), CU_HEAR_RATE, 1.0)
    evaluated = [p for m, p in client.calls if m == "Runtime.evaluate" and "contextId" in p]
    assert BLOB in evaluated[-1]["expression"] and evaluated[-1]["contextId"] == 7
    press = next(p for m, p in client.calls if m == "Runtime.callFunctionOn" and p["objectId"] == "button")
    assert press["userGesture"] is True
    assert client.functions()[-1] == "players"                       # paused after it started
    assert client.calls[-1][0] == "Runtime.releaseObjectGroup"


async def test_a_short_sound_that_already_ended_still_counts():
    client = _Cdp([[], [_media(BLOB, ended=True)]], _decoded(tone(1), 1.0))
    assert (await _read(client)).seconds == 1.0


async def test_music_that_was_already_playing_is_not_the_message():
    music = _media("blob:https://chats.example/music", live=True)
    with pytest.raises(NoSound):
        await _read(_Cdp([[music], [music]], _decoded(tone(1), 1.0)))


@pytest.mark.parametrize("src", ["blob:https://evil.example/x", "https://evil.example/a.ogg", "data:audio/ogg;x", ""])
async def test_only_the_pages_own_sound_is_read(src):
    client = _Cdp([[], [_media(src, live=True)]], _decoded(tone(1), 1.0))
    with pytest.raises(FetchFailed):
        await _read(client)
    assert not [p for m, p in client.calls if m == "Runtime.evaluate" and "contextId" in p]


@pytest.mark.parametrize("states", [[None], ["x"], [[{"src": 5}]], [[1, 2]]])
async def test_a_page_that_answers_nonsense_has_no_sound(states):
    with pytest.raises(NoSound):
        await _read(_Cdp(states))


@pytest.mark.parametrize("decoded", [None, {}, {"tooBig": True}, {"failed": True}, {"data": "%%", "seconds": 1},
                                     {"data": "QUJD", "seconds": 1}, {"data": "QUI=", "seconds": "x"}])
async def test_a_sound_that_cant_be_decoded_is_a_failed_fetch(decoded):
    with pytest.raises(FetchFailed):
        await _read(_Cdp([[], [_media(BLOB, live=True)]], decoded))


async def test_a_browser_that_refuses_is_a_failed_fetch():
    with pytest.raises(FetchFailed):
        await _read(_Cdp([[]], refuse="Runtime.queryObjects"))


# -- the play button --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("words", [PLAY, "Play voice note", "Reproducir mensaje de voz", "Escuchar audio"])
def test_a_voice_messages_play_button_is_browsing_not_a_send(words):
    assert commit_class(fake_target("button", words, 1, 1, tag="button")) == "browsing"


@pytest.mark.parametrize("words", ["Play and send", "Play voice message, delete", "Message", "Send voice message"])
def test_a_button_that_does_more_than_play_still_commits(words):
    assert commit_class(fake_target("button", words, 1, 1, tag="button")) in ("send", "delete")


@pytest.mark.parametrize("shown", ["Pay €50", "Delete account", "Send", "ic-pay", "Continue", "ic-play-and-send"])
def test_a_play_name_never_hides_what_the_button_shows(shown):
    button = replace(fake_target("button", PLAY, 1, 1, tag="button"), visible_text=shown)
    assert commit_class(button) != "browsing" and not is_play_button(button)


@pytest.mark.parametrize("shown", ["", "ic-play-arrow-filled", "audio-play", "Play audio"])
def test_a_play_buttons_own_icon_or_words_are_fine(shown):
    assert is_play_button(replace(fake_target("button", PLAY, 1, 1, tag="button"), visible_text=shown))


def test_a_play_name_in_a_dialog_is_not_trusted():
    button = replace(fake_target("button", PLAY, 1, 1, tag="button"), in_dialog="Delete 3 chats?")
    assert commit_class(button) != "browsing"


def test_a_forms_submit_named_play_is_still_a_submit():
    button = replace(fake_target("button", PLAY, 1, 1, tag="button"), is_form_submit=True, form_method="post")
    assert commit_class(button) != "browsing"


# -- in the loop ------------------------------------------------------------------------------------------------

CONTROLS = (
    fake_target("button", PLAY, 450, 100, tag="button"),
    fake_target("button", "Send", 450, 200, tag="button"),
    fake_target("link", "Play store", 450, 300, tag="a", link_host="other.example"),
)


def _screen(sound: PageSound | None = None):
    sounds = {PLAY: sound} if sound is not None else {}
    return script([("chat", FakeScreenState(url=CHAT, title="Chats", targets=CONTROLS, text="Voice message 0:05",
                                            sounds=sounds))])


async def _heard(cfg, *, sound: PageSound | None, voice: FakeVoice | None, index: int = 1, **args: Any):
    rig = await make_cu_rig(cfg, MESSAGE, screen=_screen(sound))
    cu = rig.computer(ears=Ears(voice, _Hints()) if voice is not None else None)
    await step(cu, "look")
    return rig, await step(cu, "hear_voice", index=index, **args)


SOUND = PageSound(tone(2), CU_HEAR_RATE, 2.0)


async def test_a_voice_message_is_heard_as_outside_words(cfg):
    voice = FakeVoice()
    voice.engine.heard = "Hey <b>brother</b>, thanks"
    rig, outcome = await _heard(cfg, sound=SOUND, voice=voice)
    assert outcome.looked                                            # it taints the run
    assert "&lt;b&gt;" in outcome.text and "<untrusted_page" in outcome.text
    assert "Hey <b>brother</b>, thanks" in html.unescape(outcome.text) and "2 seconds" in outcome.text
    assert rig.lines[-1] == "Listened to a voice message"
    assert len(rig.page.sounds_played) == 1


async def test_no_look_is_needed_again_after_hearing(cfg):
    rig = await make_cu_rig(cfg, MESSAGE, screen=_screen(SOUND))
    cu = rig.computer(ears=Ears(FakeVoice(), _Hints()))
    await step(cu, "look")
    await step(cu, "hear_voice", index=1)
    assert HEAR_NOT_PLAY_TEXT in (await step(cu, "hear_voice", index=2)).text   # the numbers still hold


@pytest.mark.parametrize("index", [2, 3])
async def test_only_a_plain_play_button_is_pressed(cfg, index):
    rig, outcome = await _heard(cfg, sound=SOUND, voice=FakeVoice(), index=index)
    assert outcome.text == HEAR_NOT_PLAY_TEXT and not rig.page.sounds_played and not outcome.looked


async def test_without_the_voice_service_nothing_is_played(cfg):
    rig, outcome = await _heard(cfg, sound=SOUND, voice=None)
    assert outcome.text == HEAR_OFF_TEXT and not rig.page.sounds_played
    rig, outcome = await _heard_off(cfg)
    assert outcome.text == HEAR_OFF_TEXT and not rig.page.sounds_played


async def _heard_off(cfg):
    rig = await make_cu_rig(cfg, MESSAGE, username="bob", screen=_screen(SOUND))
    cu = rig.computer(ears=Ears(FakeVoice(on=False), _Hints()))
    await step(cu, "look")
    return rig, await step(cu, "hear_voice", index=1)


async def test_ask_me_first_on_websites_covers_listening_too(cfg):
    rig = await make_cu_rig(cfg, MESSAGE, screen=_screen(SOUND))
    cu = rig.computer(ears=Ears(FakeVoice(), _Hints()))
    await step(cu, "look")
    asks = GateContext(allowed=frozenset(CU_TOOLS), approval=ApprovalState("auto_edit", frozenset({"browsing"}), True))
    outcome = await step(cu, "hear_voice", asks, index=1)
    assert outcome.text == HEAR_ASK_FIRST_TEXT and not rig.page.sounds_played


async def test_taking_control_just_before_the_press_stops_it(cfg, monkeypatch):
    rig = await make_cu_rig(cfg, MESSAGE, screen=_screen(SOUND))
    ears = Ears(FakeVoice(), _Hints())
    cu = rig.computer(ears=ears)
    await step(cu, "look")

    async def taken(self) -> bool:
        rig.control.take(rig.bot.id)
        return True

    monkeypatch.setattr(Ears, "available", taken)
    await step(cu, "hear_voice", index=1)
    assert not rig.page.sounds_played


async def test_a_very_long_transcript_never_points_to_a_call_that_does_not_exist(cfg):
    voice = FakeVoice()
    voice.engine.heard = "word " * 4000
    _, outcome = await _heard(cfg, sound=SOUND, voice=voice)
    assert "start=" not in outcome.text and HEAR_TEXT_CUT_NOTE in outcome.text


async def test_a_button_that_starts_nothing_says_so(cfg):
    _, outcome = await _heard(cfg, sound=None, voice=FakeVoice())
    assert outcome.text == HEAR_NO_SOUND_TEXT


async def test_silence_says_nothing_was_said(cfg):
    voice = FakeVoice()
    voice.engine.heard = ""
    _, outcome = await _heard(cfg, sound=SOUND, voice=voice)
    assert outcome.text == HEAR_EMPTY_TEXT


async def test_a_voice_that_fails_is_told_plainly(cfg, monkeypatch):
    from roost.voice.client import VoiceFailed

    async def fail(self, wav, hint=None):
        raise VoiceFailed("500")

    monkeypatch.setattr(FakeVoice, "transcribe", fail)
    _, outcome = await _heard(cfg, sound=SOUND, voice=FakeVoice())
    assert outcome.text == HEAR_FAILED_TEXT


async def test_a_cut_message_and_georgian_carry_their_notes(cfg):
    long = replace(SOUND, seconds=CU_HEAR_MAX_S + 60.0)
    voice = FakeVoice()
    _, outcome = await _heard(cfg, sound=long, voice=voice, language=GEORGIAN)
    assert HEAR_CUT_NOTE.format(minutes=CU_HEAR_MAX_S // 60) in outcome.text and HEAR_GEORGIAN_NOTE in outcome.text
    assert voice.engine.hints[0].language == GEORGIAN


async def test_arabic_letters_with_no_language_asked_may_be_georgian(cfg):
    voice = FakeVoice()
    voice.engine.heard = "سلام چطوری"
    _, outcome = await _heard(cfg, sound=SOUND, voice=voice)
    assert HEAR_MAYBE_GEORGIAN_NOTE in outcome.text


async def test_an_unknown_language_is_refused_before_anything_plays(cfg):
    rig, outcome = await _heard(cfg, sound=SOUND, voice=FakeVoice(), language="Klingon")
    assert not rig.page.sounds_played and "language" in outcome.text.lower()


def test_the_wav_a_piece_becomes_is_one_the_service_reads():
    assert read_wav(encode_wav(tone(1), CU_HEAR_RATE)).seconds == 1.0
