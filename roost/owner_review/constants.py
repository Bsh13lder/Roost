"""The fixed values of the owner-chat reviewer (docs/plans/2026-11-25-roost-smart-reviewer-2.md, step 4).

Its consent is your newest ``CREATE_CHECK_MESSAGES`` own messages, each read whole up to ``OWNER_REVIEW_WORDS_CHARS``;
a longer one keeps the card (the check never judges a cut message)."""

from __future__ import annotations

from typing import Final

OWNER_REVIEW_AGENT: Final = "owner-review-check"
OWNER_REVIEW_TIMEOUT_S: Final = 30.0
OWNER_REVIEW_FITS: Final = "fits"                   # the one reply that lets the step run
# The check reads the card's title and every row whole: a longer one keeps its card (it never judges a part).
OWNER_REVIEW_ROW_CHARS: Final = 2000                # the card's title and each of its rows
OWNER_REVIEW_WORDS_CHARS: Final = 2000              # each of your own messages, read whole; a longer one: the card
OWNER_REVIEW_DETAIL_CHARS: Final = 600              # the card's detail line (an app's description, a host)
OWNER_REVIEW_PER_RUN_MAX: Final = 3                 # reviewed steps one run may run; after that, the card
OWNER_REVIEWER_ENV: Final = "ROOST_OWNER_CHAT_REVIEWER"
OWNER_REVIEWER_OFF: Final = "off"
OWNER_REVIEW_REASON: Final = "owner_chat_review"
