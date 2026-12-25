"""Whether a kept skip of a skip-only tool (``mail_trash``, ``mail_send``, ``drive_share``, ``fetch_file``) holds its prepared card
step: the rows the owner saw plus the stored ids, bytes or file its Do it runs. The model's own arguments never
validate as one, so they never run from a skip (final review, Important 1)."""

from __future__ import annotations

from pydantic import BaseModel, ValidationError

from roost.approvals.models import PendingCall
from roost.routine_review.rules import ROUTINE_SKIP_ONLY_TOOLS


def _stored_models() -> dict[str, type[BaseModel]]:
    # here: the Google modules build on the approvals and review modules
    from roost.google.drive_writes import StoredShare
    from roost.google.mail_compose import StoredSend
    from roost.fetch_file.models import StoredFetch
    from roost.google.mail_sort import StoredTrash
    return {"mail_trash": StoredTrash, "mail_send": StoredSend, "drive_share": StoredShare,
            "fetch_file": StoredFetch}


def prepared_skip_only(step: PendingCall) -> bool:
    """``step`` is a skip-only tool's prepared card step: it has rows and its arguments read back as the stored step."""
    if step.tool not in ROUTINE_SKIP_ONLY_TOOLS or not step.rows or not step.arguments:
        return False
    model = _stored_models().get(step.tool)
    if model is None:
        return False
    try:
        model.model_validate(dict(step.arguments))
    except ValidationError:
        return False
    return True
