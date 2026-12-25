"""Offline expenses (owner, 2026-11-15, docs/plans/2026-11-08-roost-offline-tasks.md, Offline 2).

The phone kept an expense line while it couldn't reach Roost. ``POST /api/money/offline`` reads it exactly as
``POST /api/money/parse`` would have, as of the moment it was typed, and adds what the phone's line would have
added. A part that would need a question (an unknown ``/project``, a day after the typed moment, a repeat it can't
use) stays as plain words in the note: it never guesses. A line with no amount, or a note too long to save, is
refused (422). The phone's ``client_id`` makes it once: the same id again answers 200 with the expense it already
made, even one deleted since."""

from __future__ import annotations

from typing import Any, ClassVar

from fastapi import APIRouter, HTTPException, Request, Response

from roost.gateway.deps import CurrentUser, RequireOrigin
from roost.gateway.routes.offline_line import OfflineLineIn
from roost.money.expense_line import ExpenseLine, read_expense_line
from roost.money.expense_store import ExpenseClientIdTaken
from roost.money.models import Expense
from roost.money.service import ExpenseEntry, MoneyService
from roost.money.summary import expense_row

money_offline_router = APIRouter(prefix="/api/money", tags=["money"])

NO_AMOUNT_TEXT = "The line has no amount, so no expense was added."
# A part that would need a question, and the kind whose words then stay in the note.
_QUESTION_KINDS = (("project_question", "project"), ("day_problem", "date"), ("repeat_problem", "repeat"),
                   ("income_problem", "repeat"))


class OfflineExpenseIn(OfflineLineIn):
    EMPTY_TEXT: ClassVar[str] = "Type an amount and a few words for the expense."


def _questions(line: ExpenseLine) -> frozenset[str]:
    return frozenset(kind for field, kind in _QUESTION_KINDS if getattr(line, field))


async def _read(request: Request, user_id: str, body: OfflineExpenseIn) -> ExpenseLine:
    """The line as of ``typed_at``; read once more with any part that asks a question left as words."""
    async def read(skip: frozenset[str]) -> ExpenseLine:
        return await read_expense_line(request.app.state.projects, user_id, body.text, skip=skip,
                                       now=body.local_typed_at())
    line = await read(frozenset())
    asked = _questions(line)
    return line if not asked else await read(asked)


def _entry(line: ExpenseLine) -> ExpenseEntry:
    """What the phone's expense line would have sent had it been online (``expenseBodyOf``). ``ValueError`` (a
    422) for a line it could not have added: no amount, or a note or vendor too long."""
    if line.amount is None or line.amount_problem or line.text_problem:
        raise ValueError(line.amount_problem or line.text_problem or NO_AMOUNT_TEXT)
    return ExpenseEntry(amount=line.amount, spent_at=line.spent_at, note=line.note or None, vendor=line.vendor,
                        currency=line.shown_currency, starred=line.starred, cadence=line.cadence,
                        income=line.income)


async def _row(money: MoneyService, user_id: str, expense: Expense | None, created: bool) -> dict[str, Any]:
    if expense is None:              # only if the row vanished between the two reads: never in practice
        raise HTTPException(status_code=409, detail="Try the sync again.")
    projects = {project.id: project for project in await money.projects(user_id)}
    return {**expense_row(expense, projects.get(expense.project_id)), "created": created}


@money_offline_router.post("/offline", status_code=201, dependencies=[RequireOrigin])
async def add_offline_expense(body: OfflineExpenseIn, request: Request, response: Response,
                              user: CurrentUser) -> dict[str, Any]:
    money: MoneyService = request.app.state.money
    client_id = str(body.client_id)
    if (existing := await money.by_client_id(user.id, client_id)) is not None:
        response.status_code = 200
        return await _row(money, user.id, existing, False)
    line = await _read(request, user.id, body)
    try:
        expense, target = await money.log_expense(user.id, _entry(line), project=line.project, client_id=client_id)
    except ExpenseClientIdTaken:     # a second sync of the same line got here first
        response.status_code = 200
        return await _row(money, user.id, await money.by_client_id(user.id, client_id), False)
    except ValueError as exc:        # no amount, a note too long, or an archived project
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {**expense_row(expense, target), "created": True}
