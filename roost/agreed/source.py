"""What the agreed check reads, built only when it runs: the newest lines of your chat with this bot (the send
check's reader: only your own untainted messages are yours) and, for a change, the routine's instructions now."""

from __future__ import annotations

from typing import Any, Mapping

from roost.agreed.check import AgreedFacts
from roost.config import Config
from roost.routines.store import RoutineStore
from roost.send_check.source import chat_lines
from roost.talk.store import TalkStore


async def agreed_facts(config: Config, user_id: str, thread_id: str, bot_id: str,
                       arguments: Mapping[str, Any]) -> AgreedFacts:
    routine_id = arguments.get("routine_id")
    found = await RoutineStore(config, TalkStore(config)).get(user_id, str(routine_id)) if routine_id else None
    routine = found if found is not None and found.bot_id == bot_id else None   # another bot's is never shown
    return AgreedFacts(
        chat=await chat_lines(config, user_id, thread_id, bot_id),
        name=str(arguments.get("name") or (routine.name if routine is not None else "")),
        instructions=str(arguments.get("instructions") or ""),
        current=routine.instructions if routine is not None else "")
