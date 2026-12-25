"""The user's records: tasks, money, notes, memory and documents."""

from __future__ import annotations

from decimal import Decimal
from typing import Final

# ---------------------------------------------------------------------------
# Tasks role (roost/tasks/*) — M1 D6
# ---------------------------------------------------------------------------

MAX_TASK_TITLE_LENGTH = 200
MAX_TASK_NOTES_LENGTH = 4000
MAX_TASK_CATEGORY_LENGTH = 60
MAX_TASK_STEPS = 50
MAX_TASK_TAGS = 20
MAX_TASK_TAG_LENGTH = 40       # one #tag of a task
MAX_PRE_REMINDERS = 10
MAX_DUE_TEXT_LENGTH = 100
# LazyClaw's default reminder_offsets: one advance ping, 30 minutes before.
DEFAULT_PRE_REMINDERS: tuple[str, ...] = ("-30m",)
TASK_LIST_LIMIT = 50
# Task cards in the chat (2026-10-26): at most this many tasks drawn as cards after one run; the rest are counted.
TASK_CARDS_MAX: Final = 10
# GET /api/tasks?ids=: at most this many ids in one ask (a card line never holds more than TASK_CARDS_MAX).
TASK_IDS_QUERY_MAX: Final = 50
# Task views (Task 10): the Done view's cap, the search box's length, the most dues one bulk move touches.
TASK_DONE_VIEW_LIMIT = 100
BOARD_DONE_DAYS = 7      # the Kanban's Done column holds tasks finished in the last 7 local days
TASK_SEARCH_MAX_LENGTH = 100
MOVE_OVERDUE_MAX = 200
TASK_RANGE_MAX_DAYS = 62         # the task calendar asks for at most this many days (a six-week month grid)
UPCOMING_COUNT_DAYS = 14        # the Upcoming tab's count looks this many days ahead
TASK_NO_PROJECT = "none"         # ?project_id=none on the task list and counts: only tasks in no project (the Inbox)
# Redesign P3: a task's steps and comments.
MAX_STEP_TITLE_LENGTH = 200
STEP_WRITE_ATTEMPTS = 3          # compare-and-set tries for one steps change before "try again"
MAX_COMMENT_LENGTH = 4000
COMMENT_LIST_LIMIT = 200         # the newest comments a thread shows over HTTP, oldest first
COMMENT_TOOL_LIMIT = 20          # the newest comments list_comments shows a bot
QUICK_LINE_MAX_LENGTH = 300      # the quick-add line the Board reads as you type
# Offline tasks (docs/plans/2026-11-08-roost-offline-tasks.md): a line the phone kept offline is read as of when it
# was typed; older than this, or later than now by more than the skew, the typed time is refused.
OFFLINE_TYPED_AT_MAX_AGE_DAYS = 90
OFFLINE_CLOCK_SKEW_S = 600
# The money signs the quick-add line reads as a budget slice, and the currency each one means.
QUICK_LINE_CURRENCIES: tuple[tuple[str, str], ...] = (("€", "EUR"), ("$", "USD"), ("£", "GBP"))

# ---------------------------------------------------------------------------
# Finance role (roost/money/*) — M1 D7
# ---------------------------------------------------------------------------

DEFAULT_CURRENCY = "EUR"
CURRENCY_PATTERN = r"^[A-Z]{3}$"
# Where an expense with no project goes (LazyClaw's GENERAL_PROJECT_NAME).
GENERAL_PROJECT_NAME = "General"
MAX_EXPENSE_AMOUNT = Decimal("1000000")
MAX_CATEGORY_NAME_LENGTH = 40
MAX_EXPENSE_NOTE_LENGTH = 200
MAX_EXPENSE_VENDOR_LENGTH = 80
BULK_MOVE_MAX = 100              # expenses one bulk move may carry
# Repeating expenses (Task 12): a read makes at most this many missed charges per rule (the rest on the next read).
RECURRING_CATCH_UP_MAX = 24
UPCOMING_CHARGES_DAYS = 31       # "Upcoming charges" looks this many days ahead
PINNED_EXPENSES_MAX = 8          # starred expenses the Money tab's Pinned section shows
MONEY_RANGE_MAX_DAYS = 366       # the widest span GET /api/money/range answers
RECURRING_CADENCES = ("weekly", "monthly", "yearly")
# Money reports (Task 14): the trend's months, the CSV export's row cap, the General inbox's page.
MONEY_TREND_MONTHS = 6
MONEY_TREND_MONTHS_MAX = 24
CSV_EXPORT_MAX_ROWS = 10_000
GENERAL_INBOX_PAGE = 100
EXPENSE_LIST_LIMIT = 50
# Projects hub (H2, H8, H16): a project's status, its fixed palette (the first is the
# default), the budget bars' thresholds, list and page sizes, and a top-up's source.
PROJECT_STATUSES = ("active", "archived")
PROJECT_COLORS = ("#64748b", "#ef4444", "#f97316", "#eab308", "#22c55e", "#14b8a6", "#3b82f6", "#8b5cf6", "#ec4899")
DEFAULT_PROJECT_COLOR = PROJECT_COLORS[0]
BUDGET_WARN_PERCENT = 80          # bar turns amber
BUDGET_OVER_PERCENT = 100         # bar turns red
PROJECT_LIST_LIMIT = 100
PROJECT_PAGE_ITEMS = 20           # latest expenses / notes / documents on a project page
TOPUP_SOURCE_MAX_CHARS = 120
# Task ids one query asks for at once, when a project page reads the expenses linked to its tasks (H11).
TASK_EXPENSES_QUERY_CHUNK = 500
# The most project names one "Did you mean …?" or "Say which one: …" refusal lists (ProjectService.resolve).
PROJECT_MATCHES_SHOWN = 5
# The most task titles an expense tool's "Did you mean …?" or "several tasks match" refusal lists
# (roost/money/expense_links.py).
EXPENSE_TASK_MATCHES_SHOWN = 5
# The longest record id a money or project tool takes (an expense's, a top-up's); ids are 36-character UUIDs.
MAX_RECORD_ID_LENGTH = 64

# ---------------------------------------------------------------------------
# Notes role (roost/notes/*) — M2 D1
# ---------------------------------------------------------------------------

MAX_NOTE_TITLE_LENGTH = 200
MAX_NOTE_CONTENT_LENGTH = 100_000
MAX_NOTE_TAGS = 20
MAX_NOTE_TAG_LENGTH = 40
MAX_NOTE_QUERY_LENGTH = 200
# Search decrypts up to this many of the user's newest notes and matches in Python (D1).
NOTE_SCAN_LIMIT = 2000
NOTE_LIST_LIMIT = 200
NOTE_FIND_LIMIT = 10
NOTE_SNIPPET_CHARS = 160
NOTE_READ_MAX_CHARS = 8000
NOTE_LINKS_MAX = 50

# The SPA's Content-Security-Policy (M2 Task 5): images only from the gateway,
# data: and blob: (the PDF viewer and the Univer canvas), so markdown a note
# holds can never make the browser fetch another host.
SPA_CONTENT_SECURITY_POLICY = "img-src 'self' data: blob:"

# ---------------------------------------------------------------------------
# Memory and endless chat (roost/memory/)
# ---------------------------------------------------------------------------

MEMORY_PROMPT_BUDGET_CHARS = 1500
MEMORY_ITEM_MAX_CHARS = 240
MEMORY_PINNED_MAX = 5
# Privacy P3 (owner, 2026-11-14): besides the pinned and the ones that match the request, only this many of the
# most important memories go out; the rest stay home and recall finds them.
MEMORY_PROMPT_IMPORTANT_MAX = 3
MEMORY_TEXT_MAX_CHARS = 500
MEMORY_CAPTURE_MIN_CHARS = 40
MEMORY_CAPTURE_MAX_ITEMS = 3
MEMORY_CAPTURE_PER_HOUR = 6
MEMORY_CAPTURE_WINDOW_S = 3600
MEMORY_FADE_DAYS = 60
MEMORY_FADE_MAX_IMPORTANCE = 2
MEMORY_IMPORTANCE_DEFAULT = 3
MEMORY_IMPORTANCE_MIN = 1
MEMORY_IMPORTANCE_MAX = 5
MEMORY_SCAN_LIMIT = 500
MEMORY_RECALL_LIMIT = 10
MEMORY_WORKER_TIMEOUT_S = 60
CHAT_SUMMARY_TRIGGER = 80
CHAT_TAINT_KEEP = 12   # a tainted reply this far back (or older) is shown to the model as a placeholder
CHAT_KEEP_RECENT = 40
CHAT_SUMMARY_MAX_CHARS = 4000
CHAT_SUMMARY_INPUT_MAX_CHARS = 24000
CHAT_SUMMARY_LINE_MAX_CHARS = 1000
CHAT_SEARCH_SCAN_LIMIT = 5000
CHAT_SEARCH_LIMIT = 8
# read_owner_chat (owner, 2026-12-21): a routine, handoff or room run reads the newest part of its bot's chat.
OWNER_CHAT_READ_DEFAULT = 12
OWNER_CHAT_READ_MAX = 30
OWNER_CHAT_MESSAGE_MAX_CHARS = 600
OWNER_CHAT_SCAN_LIMIT = 400     # newest messages of any kind looked through (Reports and lines included)
CHAT_SEARCH_SNIPPET_CHARS = 200
CHAT_TEXT_SEARCH_RESULTS_MAX = 30     # GET /api/chats/search: hits across every chat
CHAT_TEXT_SEARCH_QUERY_MAX = 100       # its ?q= length

# ---------------------------------------------------------------------------
# Documents (roost/documents/*) — M2 D2
# ---------------------------------------------------------------------------

MAX_DOCUMENT_TITLE_LENGTH = 120          # LazyClaw's docs / sheets _NAME_MAX
MAX_DOC_MARKDOWN_LENGTH = 100_000
MAX_SHEET_ROWS_PER_CALL = 500
MAX_SHEET_COLS = 26
MAX_SHEET_CELL_TEXT = 1000
MAX_SHEET_CELLS_PER_CALL = 500
MAX_PDF_BYTES = 20 * 1024 * 1024
# A doc or sheet snapshot saved from the Board, in JSON characters.
MAX_DOCUMENT_PAYLOAD_CHARS = 8_000_000
# The store's last guard on any stored body (a 20 MB PDF is ~27M base64 characters).
MAX_DOCUMENT_BODY_CHARS = 30_000_000
# What read_document and GET /api/documents/{id}/text show (LazyClaw's preview caps).
DOCUMENT_READ_MAX_CHARS = 4000
SHEET_READ_MAX_ROWS = 30
SHEET_READ_MAX_COLS = 10
DOCUMENT_LIST_LIMIT = 50
# A sheet's far corner as 0-based indexes: 100,000 rows and columns A to ZZ
# (ZZ100000). A cell past it is refused, from a tool's A1 edit or a Board save,
# so no read is ever asked to cover millions of rows.
MAX_SHEET_ROW_INDEX = 99_999
MAX_SHEET_COL_INDEX = 701
# A PDF's text is read page by page and stops after this many pages, or sooner
# at DOCUMENT_READ_MAX_CHARS.
PDF_READ_MAX_PAGES = 50
# How long read_document or /text waits for a document's text before refusing plainly.
DOCUMENT_READ_TIMEOUT_SECONDS = 20
