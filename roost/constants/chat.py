"""Profile, computer, Home, the stuck flow, quick lines, helpers and day notes."""

from __future__ import annotations

from typing import Final

# ---------------------------------------------------------------------------
# Profile (S1.9) — roost/talk/links.py, roost/gateway/routes/profile.py
# ---------------------------------------------------------------------------

# The Links tab shows at most this many distinct URLs.
LINKS_LIMIT = 200
# How many of a bot's own newest messages (across its own threads, not rooms)
# are scanned for links.
LINK_SCAN_MESSAGES = 2000
# The Documents tab's "Made by <bot>" lists, per record kind.
MADE_LIST_LIMIT = 50

# ---------------------------------------------------------------------------
# Computer (S1.8) — roost/desk/control.py, roost/desk/browser.py
# ---------------------------------------------------------------------------

# How long a bot's browser call waits while the user holds control (OpenMausBot's CONTROL_WAIT_MS).
CONTROL_WAIT_SECONDS = 45.0
SCREENSHOT_JPEG_QUALITY = 60

# ---------------------------------------------------------------------------
# Home (S1.4) — roost/talk/chats.py
# ---------------------------------------------------------------------------

# A chat row's one-line preview of its newest message, in characters (… included).
CHAT_PREVIEW_CHARS = 120

# ---------------------------------------------------------------------------
# Stuck flow (Piece A) — roost/desk/stuck.py, roost/stuck/
# ---------------------------------------------------------------------------

# All markers are lowercase: the detector matches them against casefolded text.
STUCK_CHALLENGE_WAIT_SECONDS = 8.0      # rung 1: wait this long, then repeat the call once
# Owner, 2026-10-31 ("when it hits an error, just reload the page"): open_page waits each of these and loads the
# page again while it answers a server error (5xx); roost/talk/server_error.py.
SERVER_ERROR_RELOAD_WAITS_S: Final = (3.0, 8.0)
STUCK_THIN_PAGE_CHARS = 1500            # a page with at most this much text is "thin" (a wall, not content)
STUCK_REASON_MAX_CHARS = 300            # ask_for_help's reason
STUCK_REQUEST_MAX_CHARS = 2000          # the original request kept on the card
STUCK_LIST_LIMIT = 50                   # GET /api/stuck
STUCK_CHALLENGE_TITLE_MARKERS = ("just a moment", "attention required", "verify you are human", "checking your browser")
STUCK_CHALLENGE_TEXT_MARKERS = ("verify you are human", "checking if the site connection is secure",
                                "enable javascript and cookies to continue", "press and hold",
                                "complete the security check", "are you a robot")
STUCK_CHALLENGE_URL_MARKERS = ("__cf_chl",)
STUCK_LOGIN_MARKERS = ("login", "log in", "log-in", "signin", "sign in", "sign-in")
STUCK_CODE_MARKERS = ("verification code", "two-factor", "2-step verification", "two-step verification",
                      "enter the code", "one-time code", "authentication code", "security code")
STUCK_REFUSED_STATUSES = frozenset({403, 429})
STUCK_PASSWORD_SELECTOR = 'input[type="password"]'
STUCK_CAPTCHA_FRAME_SELECTOR = ('iframe[src*="hcaptcha.com"], iframe[src*="challenges.cloudflare.com"], '
                                'iframe[src*="/recaptcha/"]:not([src*="size=invisible"])')
# "Use my main Brave" (Task 6): the keeper runs this argv plus the checked URL, with no shell.
MAIN_BROWSER_OPEN_ARGV = ("/usr/bin/open", "-a", "Brave Browser")
MAIN_BROWSER_OPEN_TIMEOUT_S = 10.0
MAIN_BROWSER_URL_MAX_CHARS = 2048

# Tasks & Money polish: the quick line's grammar and the task fields.
PM_GUESS_HOURS: Final = range(1, 8)          # a bare "at 5" is the afternoon: 1-7 means 13:00-19:00
TASK_ESTIMATE_MAX_MINUTES: Final = 6000
DAY_ONLY_DUE_HOUR: Final = 9                 # a "1h before" reminder on a day-only due counts from 09:00 local time
REPEAT_DEFAULT_HOUR: Final = 9               # a repeat word with no time ("every Monday") runs at 09:00 local time

REPEAT_RULE_MAX_EVERY: Final = 365           # "every N days/weeks/months": N is 1 to this (Amendment T)
PASTE_MAX_LINES: Final = 50                  # a pasted list makes at most this many tasks (and steps) at once
PASTE_MAX_LENGTH: Final = 20_000             # characters a pasted list may hold
EXPRESSION_MAX_TERMS: Final = 6              # numbers in one money sum ("€2x31"): at most this many

# Helpers (Models & helpers, Tasks 6-7): read-only workers a bot sends out at once.
MAX_HELPERS_AT_ONCE = 3
MAX_HELPERS_PER_RUN = 6
HELPER_MAX_STEPS = 12
HELPER_MAX_SECONDS = 300
HELPER_TASK_MAX_CHARS = 4000
HELPER_REPORT_MAX_CHARS = 4000

# Day notes (Board redesign G7)
MAX_DAY_NOTE_LENGTH = 500
MAX_DAY_NOTES_PER_DAY = 20
DAY_NOTES_RANGE_MAX_DAYS = 62
DAY_NOTE_MAX_YEARS = 5
DAY_NOTES_LIST_LIMIT = 2000
