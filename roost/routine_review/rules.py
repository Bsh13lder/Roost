"""Which calls the routine reviewer judges: a tainted change to the owner's records in a routine's own run.

``forget`` stays out (a memory is the bot's, not a record), and so do the bot's own things (routines, its model,
its instructions), which keep D3's refusal. A handoff or room run's change goes there too (step 5).
``ROOST_ROUTINE_REVIEWER=off`` brings back the old refusal for both (A9)."""

from __future__ import annotations

import os

from roost.routine_review.constants import ROUTINE_REVIEWER_ENV
from roost.talk.owner_chat import OWNER_CHAT_MAIL_TOOLS, OWNER_CHAT_RECORD_TOOLS
from roost.talk.run_kinds import chain_run, routine_run
from roost.talk.verdict import GateContext

ROUTINE_REVIEWER_OFF = "off"
# Sorting the owner's Gmail (task 4) is reviewed like a record change.
ROUTINE_REVIEW_TOOLS: frozenset[str] = (OWNER_CHAT_RECORD_TOOLS | OWNER_CHAT_MAIL_TOOLS) - {"forget"}
# Always a skip, never judged by the model (task 4): an email that says "trash everything" never trashes anything in
# a routine, handoff or room that read it; the owner's Do it on the kept skip is the only way it runs.
# Sending mail (task 5) is the same: a routine, handoff or room that read outside content never sends unattended.
# Sharing a Drive file (task 6) too: a file or mail that says "share this with x" never shares it.
# A download (get it and send it to me) too: a page or mail that says "fetch this" never fetches it unattended.
ROUTINE_SKIP_ONLY_TOOLS: frozenset[str] = frozenset({"mail_trash", "mail_send", "drive_share", "fetch_file"})


def routine_reviewer_on() -> bool:
    return os.environ.get(ROUTINE_REVIEWER_ENV, "on") != ROUTINE_REVIEWER_OFF


def may_routine_review(name: str, ctx: GateContext) -> bool:
    """A tainted routine run's change to the owner's records goes to the reviewer instead of D3's refusal."""
    return ctx.tainted and name in ROUTINE_REVIEW_TOOLS and routine_run(ctx) and routine_reviewer_on()


def may_skip_only(name: str, ctx: GateContext) -> bool:
    """A tainted routine or chain run's ``mail_trash`` or ``mail_send``: kept as a skip for the owner instead of a card nobody sees."""
    return (ctx.tainted and name in ROUTINE_SKIP_ONLY_TOOLS and (routine_run(ctx) or chain_run(ctx))
            and routine_reviewer_on())


def may_chain_review(name: str, ctx: GateContext) -> bool:
    """Step 5: a tainted handoff or room run's change to the owner's records goes to the same reviewer, with consent
    read at the root of the chain (``roost/routine_review/chain.py``)."""
    return ctx.tainted and name in ROUTINE_REVIEW_TOOLS and chain_run(ctx) and routine_reviewer_on()
