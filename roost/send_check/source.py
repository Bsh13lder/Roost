"""What the Send check reads, built only when it runs: the newest lines of your chat with this bot (your own words
and the bot's replies, a web-tainted reply included, since it may hold the draft you approved; a user-role line
that kept a page's taint is never yours) and the boxes the click would send. A draft the card couldn't show whole
(``cut``) reaches the check as no draft, so it is the card."""

from __future__ import annotations

from roost.config import Config
from roost.computer_use.models import ActResolution
from roost.send_check.check import ChatLine, SendFacts
from roost.send_check.constants import SEND_CHECK_CHAT_LINES, SEND_CHECK_DRAFT_CHARS
from roost.talk.store import Message, TalkStore

_SCAN = SEND_CHECK_CHAT_LINES * 4      # cards, steps and lines between the messages


def _line(message: Message, bot_id: str) -> ChatLine | None:
    if message.kind != "text" or not message.body.strip():
        return None
    if message.role == "user" and message.author_bot_id is None and not message.tainted:
        return ChatLine("user", message.body)
    if message.role == "bot" and message.author_bot_id in (None, bot_id):
        return ChatLine("bot", message.body)
    return None


async def chat_lines(config: Config, user_id: str, thread_id: str, bot_id: str) -> tuple[ChatLine, ...]:
    if not thread_id:
        return ()
    messages = await TalkStore(config).list_latest_messages(user_id, thread_id, _SCAN)
    lines = [line for line in (_line(m, bot_id) for m in messages) if line is not None]
    return tuple(lines[-SEND_CHECK_CHAT_LINES:])


def send_facts(chat: tuple[ChatLine, ...], drafts: tuple[tuple[str, str], ...], cut: bool,
               r: ActResolution | None) -> SendFacts:
    target = r.target if r is not None else None
    button = (target.text or target.visible_text) if target is not None else ""
    whole = not cut and all(len(text) <= SEND_CHECK_DRAFT_CHARS for _, text in drafts)   # review C1
    return SendFacts(chat=chat, drafts=drafts if whole else (), host=r.host if r is not None else "", button=button)
