"""``hear_voice``: listening to a voice message on a page (owner, 2026-12-26, "why bots can't hear on WhatsApp").

``ComputerUse`` mixes this in. The number must be a plain play button (``commit_class`` says browsing and its words
say play). Roost presses it in the page, reads the sound that starts there, pauses it (``roost/desk/page_sound.py``)
and has the Mac's voice service write down its words (``roost/voice/ears.py``). The sender may see the message as
played, so with On websites set to Ask me first it isn't pressed.

The words are outside content: escaped in ``<untrusted_page>`` and ``looked``, so the run is tainted as by a look.
The sound itself is never stored, logged or shown to a model."""

from __future__ import annotations

import unicodedata

from roost.computer_use import aim
from roost.computer_use import session as loop
from roost.computer_use.commit_words import commit_class
from roost.computer_use.gate_rules import BROWSING_TOPIC
from roost.computer_use.hear_texts import (
    HEAR_ASK_FIRST_TEXT, HEAR_CUT_NOTE, HEAR_EMPTY_TEXT, HEAR_FAILED_TEXT, HEAR_GEORGIAN_NOTE,
    HEAR_MAYBE_GEORGIAN_NOTE, HEAR_NO_SOUND_TEXT, HEAR_NOT_PLAY_TEXT, HEAR_OFF_TEXT, HEAR_SOUND_FAILED_TEXT,
    HEAR_TEXT_CUT_NOTE, HEAR_WHAT,
)
from roost.computer_use.lines import act_line
from roost.computer_use.models import HearVoiceIn, PageTarget
from roost.computer_use.outcome import CuOutcome
from roost.computer_use.read_text import read_reply
from roost.constants import CU_HEAR_MAX_S, CU_PLAY_WORDS, CU_READ_TEXT_CHARS
from roost.desk.page_fetch import FetchFailed
from roost.desk.page_sound import NoSound, PageSound
from roost.talk.verdict import GateContext
from roost.voice.client import VoiceFailed, VoiceUnavailable
from roost.voice.constants import GEORGIAN

_BUTTON = "button"
_ARABIC = "ARABIC"
_MINUTE_S = 60


def is_play_button(target: PageTarget | None) -> bool:
    """A button whose own words say play, and nothing a click there could commit to."""
    if target is None or target.kind != _BUTTON or target.link_host or commit_class(target) != "browsing":
        return False
    return bool(CU_PLAY_WORDS & set(target.text.casefold().replace("-", " ").split()))


def _mostly_arabic_letters(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    arabic = sum(unicodedata.name(c, "").startswith(_ARABIC) for c in letters)
    return bool(letters) and arabic * 2 > len(letters)


def _notes(sound: PageSound, text: str, language: str | None) -> tuple[str, ...]:
    cut = HEAR_CUT_NOTE.format(minutes=CU_HEAR_MAX_S // _MINUTE_S) if sound.seconds > CU_HEAR_MAX_S else ""
    georgian = HEAR_GEORGIAN_NOTE if language == GEORGIAN else ""
    maybe = HEAR_MAYBE_GEORGIAN_NOTE if language is None and _mostly_arabic_letters(text) else ""
    words_cut = HEAR_TEXT_CUT_NOTE if len(text) > CU_READ_TEXT_CHARS else ""
    return tuple(note for note in (cut, words_cut, georgian, maybe) if note)


class VoiceHearing:
    """Mixed into ``ComputerUse``: every attribute it reads (``_desk``, ``_marks``, ``_ears``…) is the runner's."""

    async def _hear_voice(self, args: HearVoiceIn, ctx: GateContext) -> CuOutcome:
        self._require_hands()
        page = self._desk.page()
        url = await page.url()
        target, why = await aim.indexed(page, self._marks, args.index, url)
        if why:
            return CuOutcome(why)
        if not is_play_button(target):
            return CuOutcome(HEAR_NOT_PLAY_TEXT)
        if ctx.approval is not None and BROWSING_TOPIC in ctx.approval.ask_topics:
            return CuOutcome(HEAR_ASK_FIRST_TEXT)
        if self._ears is None or not await self._ears.available():
            return CuOutcome(HEAR_OFF_TEXT)           # asked before anything is marked as played
        await self._announce(act_line("hear_voice", None, {}))
        self.state = loop.after_read(self.state)
        self._require_hands()                         # you may have taken the computer while it asked
        try:
            sound = await page.play_sound(target.node_id, url)
        except NoSound:
            return CuOutcome(HEAR_NO_SOUND_TEXT)
        except FetchFailed as exc:
            return CuOutcome(HEAR_SOUND_FAILED_TEXT.format(why=exc))
        return await self._heard(args, url, sound)

    async def _heard(self, args: HearVoiceIn, url: str, sound: PageSound) -> CuOutcome:
        try:
            text = await self._ears.words(self._run.user_id, self._run.bot_id, sound.pcm, sound.rate, args.language)
        except (VoiceUnavailable, VoiceFailed):
            return CuOutcome(HEAR_FAILED_TEXT)
        if not text:
            return CuOutcome(HEAR_EMPTY_TEXT)
        what = HEAR_WHAT.format(seconds=max(1, round(sound.seconds)))
        reply = read_reply(url, what, text[:CU_READ_TEXT_CHARS], start=0, find=None, again="hear_voice")
        return CuOutcome("\n".join((reply, *_notes(sound, text, args.language))), url=url, looked=True)
