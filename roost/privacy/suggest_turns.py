"""Which of your messages the name finder already suggested from: a run makes one model call per step, and each
step re-sends the same history, so only your newest own message (a user turn) is read, once (names you choose, Task 2
fix rounds 1-2; kept only after the finder read it and suggest did not fail). Kept in memory, at most ``SUGGESTED_TURNS_KEPT`` entries, the oldest dropped first; a restart may
suggest a message once more, which only adds one to its ``seen``."""

from __future__ import annotations

import hashlib
from collections import OrderedDict

from roost.llm.types import ModelRequest, PrivacyScope
from roost.privacy.constants import SUGGESTED_TURNS_KEPT

TurnKey = tuple[str, str, str]

_claimed: "OrderedDict[TurnKey, None]" = OrderedDict()


def newest_own_text(request: ModelRequest) -> int | None:
    """The index (in the system-first text list) of the newest turn that is your own message; None when there is
    none. Only a user turn counts: a tool result changes on every step, and the system prompt never does."""
    for index in range(len(request.turns) - 1, -1, -1):
        if request.turns[index].role == "user":
            return index + 1
    return None


def turn_key(scope: PrivacyScope, text: str) -> TurnKey:
    return (scope.user_id, scope.thread_id or "", hashlib.sha256(text.encode("utf-8")).hexdigest())


def is_claimed(key: TurnKey) -> bool:
    return key in _claimed


def claim(key: TurnKey) -> None:
    """Keep ``key`` as suggested from (the oldest kept key drops past ``SUGGESTED_TURNS_KEPT``)."""
    _claimed[key] = None
    while len(_claimed) > SUGGESTED_TURNS_KEPT:
        _claimed.popitem(last=False)


def forget_all() -> None:
    """For tests: forget every claimed turn."""
    _claimed.clear()
