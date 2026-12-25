"""Auth, threads and messages, the desk facade's inputs, the work queue and handoffs."""

from __future__ import annotations

from typing import Final

from roost.constants.core import MAX_RUN_SECONDS

# ---------------------------------------------------------------------------
# Auth — account credentials and rate limits (roost/gateway/auth.py)
# ---------------------------------------------------------------------------

MIN_USERNAME_LENGTH = 1
MAX_USERNAME_LENGTH = 64
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

SESSION_LIFETIME_HOURS = 720  # 30 days

# Per-IP login attempts.
LOGIN_RATE_LIMIT_PER_IP = 5
LOGIN_RATE_WINDOW_S = 60
# Per-username login attempts — catches a botnet spreading guesses
# across many source IPs, which the per-IP limit alone would miss.
LOGIN_RATE_LIMIT_PER_USERNAME = 10
LOGIN_USERNAME_WINDOW_S = 3600
# Per-IP registration attempts. Registration itself is also closed after
# the first account exists (see the HTTP API contract), so this mainly
# guards the single-account creation window.
REGISTER_RATE_LIMIT_PER_IP = 3
REGISTER_RATE_WINDOW_S = 3600

# ---------------------------------------------------------------------------
# Talk — threads/messages (roost/talk/store.py, roost/gateway/routes/threads.py)
# ---------------------------------------------------------------------------

# Contract: "POST /api/threads/{thread_id}/messages | {text: 1..8000}".
MIN_MESSAGE_TEXT_LENGTH = 1
MAX_MESSAGE_TEXT_LENGTH = 8000
# Not specified by the contract; a thread title is a short label, not
# message content, so it gets its own (smaller) cap.
MAX_THREAD_TITLE_LENGTH = 200
# Contract: "list_messages(self, ..., after_seq: int = 0, limit: int = 200)".
DEFAULT_MESSAGE_PAGE_LIMIT = 200

# ---------------------------------------------------------------------------
# Desk — browser/workspace facade (roost/desk/*, roost/gateway/routes/desk.py)
# ---------------------------------------------------------------------------

# Contract: "POST .../desk/workspace/exec | {command: 1..2000}".
MIN_EXEC_COMMAND_LENGTH = 1
MAX_EXEC_COMMAND_LENGTH = 2000

# ---------------------------------------------------------------------------
# Work queue (roost/work/*, roost/talk/runner.py) — spec §4.2, §11 step 5
# ---------------------------------------------------------------------------

# Items in a row for one thread become one turn; at most this many.
MAX_BATCH_ITEMS = 20
# A claimed item's lease outlives the run's own wall-time cap.
WORK_LEASE_SECONDS = MAX_RUN_SECONDS + 60
# How much of a call an "interrupted, outcome unknown" note quotes.
INFLIGHT_DESCRIPTION_CHARS = 160
# How much of a dropped message a Stop note quotes.
DROPPED_PREVIEW_CHARS = 80

# Spec A14: the per-bot daily cap (runs per local day; owner 2026-11-03: 500, and helper runs don't count).
DAILY_RUN_CAP = 500

# ---------------------------------------------------------------------------
# Handoffs (roost/talk/team_tools.py) — D-C, spec §11 step 17
# ---------------------------------------------------------------------------

HANDOFF_TIMEOUT_S = 600           # an asker waits at most 10 minutes
MAX_HANDOFF_DEPTH = 3             # Chief → Scout → Quill → Wren, and no further
MAX_HANDOFFS_PER_RUN = 6
HANDOFF_PREVIEW_CHARS = 140       # how much of a reply the "Scout → Chief: …" line shows
# M2 Task 3 fix round 1, finding 2: a hand-over's task is often "the full
# content" a bot gathered (a long task list, a month of expenses) on its way
# to ask_bot docs — a human-sized chat cap (MAX_MESSAGE_TEXT_LENGTH) refused
# it with no hint that length was the problem. Same ceiling as a doc's own
# markdown (MAX_DOC_MARKDOWN_LENGTH), since that is what it is usually bound for.
MAX_HANDOFF_TASK_LENGTH = 100_000
# @bot in a bot's chat (roost/talk/mentions.py): at most this many other bots get one of your messages.
MENTIONS_PER_MESSAGE_MAX: Final = 3
# #project in a bot's chat (2026-10-26): at most this many projects named in one message reach the run's prompt.
CHAT_PROJECTS_PER_MESSAGE_MAX: Final = 3
# Owner, 2026-12-01: a model step or tool call slower than this logs one warning (name and seconds only).
SLOW_STEP_WARN_S: Final = 30.0
