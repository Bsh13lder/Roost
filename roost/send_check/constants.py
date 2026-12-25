"""The Send check's fixed values (owner, 2026-12-21)."""

from __future__ import annotations

from typing import Final

from roost.auto_review.constants import WHY_SEND_UNSURE  # noqa: F401  (the card's and the audit's fixed key)
from roost.constants import CU_BOX_TEXT_MAX_CHARS
from roost.owner_words.constants import OWNER_CHECK_TIMEOUT_S

SEND_CHECK_AGENT: Final = "send_check"
SEND_CHECK_FITS: Final = "fits"
SEND_CHECK_TIMEOUT_S: Final = OWNER_CHECK_TIMEOUT_S
# A message to a person ("Send", "Send for 14 Connects", Enter in a chat box): a form's submit or accept (a booking's
# Continue after the bot typed your name) is not checked (full suite, 2026-12-21).
SEND_CHECK_CLASSES: Final = frozenset({"send"})
SEND_CHECK_CHAT_LINES: Final = 12          # the newest lines of your chat the check reads, both sides
SEND_CHECK_LINE_CHARS: Final = 2000        # each line's cap (its tail: a long reply ends with its draft)
SEND_CHECK_DRAFT_CHARS: Final = CU_BOX_TEXT_MAX_CHARS   # each box whole: a longer one is never checked, so the card
SEND_CHECK_LABEL_CHARS: Final = 200
SEND_CHECK_SWITCH: Final = "ROOST_SEND_CHECK"   # "off": a send in your own chat runs unchecked, as before
