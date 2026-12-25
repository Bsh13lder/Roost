"""Limits and names of the routine reviewer (smart reviewer plan, docs/plans/2026-11-24-roost-smart-reviewer.md)."""

# Beyond it the bot gets the plain refusal and nothing is stored. The count is per run_id, which is one claimed
# work-queue batch (roost/talk/runner.py), so a routine run resumed after a card starts a fresh count.
ROUTINE_SKIPS_PER_RUN_MAX = 10
ROUTINE_SKIPS_LIST_MAX = 100            # My turn lists at most this many open skips
ROUTINE_ALLOWANCES_PER_ROUTINE_MAX = 20
ROUTINE_REVIEW_AGENT = "routine-review-check"
ROUTINE_REVIEW_TIMEOUT_S = 30.0
ROUTINE_REVIEW_FITS = "fits"
ROUTINE_REVIEW_INSTRUCTIONS_CHARS = 4000
ROUTINE_REVIEW_ROW_CHARS = 2000         # a title, record or row longer than this is a skip (read whole)
ROUTINE_REVIEW_ANSWERS_MAX = 5
ROUTINE_REVIEWER_ENV = "ROOST_ROUTINE_REVIEWER"

# Steps 3–6 (docs/plans/2026-11-25-roost-smart-reviewer-2.md)
ROUTINE_SKIP_STREAK_MAX = 3             # skips in a row that end a routine run (R3.2)
ROUTINE_SKIPS_PER_DAY_MAX = 20          # per routine and local day; past it the reviewer is off for it (R3.2)
ROUTINE_ACT_AGENT = "routine-act-check"
ROUTINE_ACT_LABEL_CHARS = 300          # a button, box label or host longer than this is a skip
ROUTINE_ACT_DRAFT_CHARS = 2000         # typed text longer than this is a skip (read whole)
CHAIN_CONSENT_MESSAGES = 3
CHAIN_CONSENT_CHARS = 2000             # a longer message of yours is no consent, never cut
ACT_TOOL_PREFIX = "act:"   # an act allowance's tool key: "act:send", "act:post", "act:submit", "act:accept"
