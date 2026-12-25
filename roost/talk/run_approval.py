"""A run's approval state and Mac folder lines, built from the bot's settings. Moved out of
``TurnRunner._with_approval`` / ``_mac_folders`` (``roost/talk/runner.py``) unchanged (smart reviewer 2, task 1)."""

from __future__ import annotations

from dataclasses import replace

from roost.approvals.models import ApprovalState
from roost.approvals.upload_hosts import approved_file_uploads, approved_upload_hosts
from roost.approvals.wiring import ApprovalWiring
from roost.bots.models import Bot
from roost.choices.decisions import DecisionBook
from roost.mac.models import FolderLine
from roost.purchases.allowances import approved_purchases
from roost.routines.hooks import RoutineHooks
from roost.talk.turn import RunInputs, _may_open_cards, _routine_run


async def with_approval(inputs: RunInputs, bot: Bot, *, approvals: ApprovalWiring | None, routines: RoutineHooks | None,
                        decisions: DecisionBook | None, user_id: str) -> RunInputs:
    """This run's approval state: the bot's mode and topic switches, the Mac writes it has made lately,
    its live session OKs, the sites a Yes on an upload card covers, the spend limit and what an Allow on a
    Purchase card still covers (your own chat only), and whether the run may park on a card (only your own chat may). ``routines`` is the
    runner's ``RoutineHooks`` (or None)."""
    inputs = replace(inputs, decisions=decisions,   # routine_review: the smart reviewer's kit
                     routine_review=routines.review if routines is not None else None)
    wiring = approvals
    if wiring is None:
        return inputs
    own_chat = _may_open_cards(inputs)   # buy on your word: the limit and a card's allowance, your own chat only
    state = ApprovalState(
        mode=bot.approval.mode, ask_topics=bot.approval.ask_topics,
        cards=_may_open_cards(inputs) or _routine_run(inputs),
        mac_writes=wiring.limits.writes(bot.id) if wiring.limits is not None else 0,
        session_folders=wiring.sessions.folders(user_id, bot.id),
        standing=await routines.standing_for(user_id, inputs.items) if routines is not None else None,
        auto_review=bot.approval.auto_review and _may_open_cards(inputs),   # Full auto: your own chat only
        upload_hosts=await approved_upload_hosts(wiring.store, user_id, inputs.items),   # one Yes, the set
        upload_files=await approved_file_uploads(wiring.store, user_id, inputs.items),   # one Yes, that file
        spend_limit=await wiring.spend_limits.get(user_id) if own_chat and wiring.spend_limits is not None else 0.0,
        purchases=await approved_purchases(wiring.store, user_id, inputs.items) if own_chat else (),
    )
    live = (lambda: wiring.limits.writes(bot.id)) if wiring.limits is not None else None
    return replace(inputs, approval=state, mac_writes_now=live,
                   mac_folders=await mac_folders(approvals, user_id, bot.id))


async def mac_folders(approvals: ApprovalWiring | None, user_id: str, bot_id: str) -> tuple[FolderLine, ...]:
    grants = approvals.grants if approvals is not None else None
    found = await grants.for_bot(user_id, bot_id) if grants is not None else None
    return tuple(FolderLine(g.label, g.access, g.read_policy) for g in found or ())
