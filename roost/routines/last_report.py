"""A routine run's own last report (owner, 2026-12-01, after Gela's "Urgent overdue tasks check" told the same overdue
task five times a day).

``last_report`` reads the routine's run log backwards for the newest bot reply that was not "[nothing new]" and
returns it, clipped, for the run's section (``routine_section``). It never makes a run tainted that wasn't: a reply
from a tainted run is returned only for a routine whose runs start tainted anyway (``routine_tainted``)."""

from __future__ import annotations

from roost.constants import ROUTINE_LAST_REPORT_MAX_CHARS, ROUTINE_LAST_REPORT_SCAN
from roost.routines.reports import is_quiet
from roost.talk.store import TalkStore

_BOT = "bot"


async def last_report(talk: TalkStore, user_id: str, thread_id: str, *, routine_tainted: bool) -> str:
    """The newest real report in the run log ``thread_id``, clipped; ``""`` when there is none it may show."""
    messages = await talk.list_latest_messages(user_id, thread_id, ROUTINE_LAST_REPORT_SCAN)
    for message in reversed(messages):
        if message.role != _BOT or not message.body.strip() or is_quiet(message.body):
            continue
        if message.tainted and not routine_tainted:
            return ""                    # the newest real report came from web content: never taint a clean run
        return message.body.strip()[:ROUTINE_LAST_REPORT_MAX_CHARS]
    return ""
