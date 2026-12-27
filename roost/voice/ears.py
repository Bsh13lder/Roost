"""What a bot's ``hear_voice`` listens with: the Mac's voice service, given someone else's recording as PCM
(owner, 2026-12-26). The sound stays between the bot's computer, the gateway's memory and the Mac: it is never
stored, logged or sent to a model; only its words go on, as outside content.

The names the owner uses help it (``HearHints``), the owner's own voice language never does: it is another person
speaking, in the language the bot names or the one the model hears."""

from __future__ import annotations

from typing import Protocol

from roost.voice.client import Voice
from roost.voice.constants import VOICE_EAR_PIECE_S
from roost.voice.cuts import cut_quiet
from roost.voice.envelope import HearHint
from roost.voice.wav import encode_wav


class _Hints(Protocol):
    async def for_bot(self, user_id: str, bot_id: str | None, *, partial: bool = False) -> HearHint: ...


class Ears:
    def __init__(self, voice: Voice, hints: _Hints) -> None:
        self._voice, self._hints = voice, hints

    async def available(self) -> bool:
        return await self._voice.available()

    async def words(self, user_id: str, bot_id: str, pcm: bytes, rate: int, language: str | None) -> str:
        """The recording's words ("" when nothing was said). ``VoiceUnavailable`` or ``VoiceFailed`` as they come."""
        names = (await self._hints.for_bot(user_id, bot_id)).terms
        hint = HearHint(terms=names, language=language)
        heard = [await self._voice.transcribe(encode_wav(piece, rate), hint)
                 for piece in cut_quiet(pcm, rate, VOICE_EAR_PIECE_S)]
        return " ".join(text for text in heard if text)
