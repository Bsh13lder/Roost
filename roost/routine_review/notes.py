"""A chain skip's line in your chat (smart reviewer 2, step 5, R5.1 / A4): "Helper didn't run this, since it didn't
fit what you asked: Delete task “Buy milk”", with Do it · Dismiss under it.

The line is a ``skip_note`` message (role ``activity``) in the chat where your words started the chain: your 1:1
chat, or the room. Its body is JSON ``{skip_id, title, text}``; the web loads the skip by its id for the chips. It is
UI only: never replayed to the model, and the chat list previews it in fixed words (``SKIP_NOTE_PREVIEW``), never the
skip's title. The title is a bot's words from a run that read outside content, so the line is tainted and wears the
web mark. A line that can't be posted never undoes the stored skip; only the exception's type is logged."""

from __future__ import annotations

import json
import logging
from typing import Final

from roost.bots.store import BotStore
from roost.events.hub import EventHub
from roost.routine_review.models import RoutineSkip
from roost.talk.store import Message, TalkStore, message_out

logger = logging.getLogger(__name__)

SKIP_NOTE_KIND: Final = "skip_note"
SKIP_NOTE_TEXT: Final = "{bot} didn't run this, since it didn't fit what you asked: {title}"
SKIP_NOTE_PREVIEW: Final = "Didn't run a change: waiting for you"
SKIP_NOTE_BOT_FALLBACK: Final = "A bot"   # the bot was retired between the skip and its line


def skip_note_text(bot_name: str, title: str) -> str:
    return SKIP_NOTE_TEXT.format(bot=bot_name or SKIP_NOTE_BOT_FALLBACK, title=title)


async def post_skip_note(talk: TalkStore, events: EventHub | None, user_id: str, chat_thread_id: str, bot_id: str,
                         skip: RoutineSkip, bot_name: str) -> Message:
    """Post the skip's line in ``chat_thread_id`` and publish it as a ``message`` frame (with a hub wired)."""
    title = skip.step.title
    body = json.dumps({"skip_id": skip.id, "title": title, "text": skip_note_text(bot_name, title)})
    message = await talk.add_message(user_id, chat_thread_id, "activity", body, tainted=True, kind=SKIP_NOTE_KIND,
                                     author_bot_id=bot_id)
    if events is not None:
        await events.publish(user_id, {"type": "message", "thread_id": chat_thread_id,
                                       "message": message_out(message)})
    return message


class SkipNotes:
    """Wired once per app: posts a chain skip's line where its chain started (A4)."""

    def __init__(self, talk: TalkStore, bots: BotStore) -> None:
        self._talk = talk
        self._bots = bots

    async def post(self, events: EventHub | None, skip: RoutineSkip) -> Message | None:
        """The skip's line, or ``None`` when it has no chat (a routine's chain) or the line failed (logged by type)."""
        if skip.chat_thread_id is None:
            return None
        try:
            bot = await self._bots.get(skip.user_id, skip.bot_id)
            return await post_skip_note(self._talk, events, skip.user_id, skip.chat_thread_id, skip.bot_id, skip,
                                        bot.name if bot is not None else "")
        except Exception as exc:
            logger.warning("Posting a skip's line failed for bot %s: %s", skip.bot_id, type(exc).__name__)
            return None
