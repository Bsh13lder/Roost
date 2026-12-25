"""Routines and Plan, the routine watch, and the chat feel's cards."""

from __future__ import annotations

from typing import Final

# --- Routines and Plan ---
ROUTINE_MAX_TIMES: Final = 12
ROUTINE_MIN_INTERVAL_MINUTES: Final = 15
ROUTINE_CRON_CHECK_FIRES: Final = 50
ROUTINE_TICK_SECONDS: Final = 30
ROUTINE_JITTER_SECONDS: Final = 90
ROUTINE_LATE_GRACE_SECONDS: Final = 600
ROUTINE_TICK_MAX_FIRES: Final = 50
SCHEDULER_TICK_TIMEOUT_SECONDS: Final = 20
SCHEDULER_TICK_OVERRIDE_MAX_SECONDS: Final = 3600   # the scripted E2E's ROOST_SCHEDULER_TICK_SECONDS upper bound
ROUTINES_PER_BOT_MAX: Final = 20
ROUTINE_MODEL_FAILURES_MAX: Final = 2   # a routine's own model: failed runs in a row before it goes back to the bot's
ROUTINES_PER_USER_MAX: Final = 100
ROUTINE_NAME_MAX: Final = 80
ROUTINE_INSTRUCTIONS_MAX: Final = 4000
ROUTINE_PREVIEW_COUNT: Final = 5
ROUTINE_CARD_PREVIEW_COUNT: Final = 3
ROUTINE_RUNS_PAGE: Final = 50
ROUTINE_RECENT_RUNS_DEFAULT: Final = 20   # GET /api/routines/runs without ?limit=
ROUTINE_RECENT_RUNS_MAX: Final = 100
RUN_LOG_RETENTION_DAYS: Final = 90
ROUTINE_ASK_MAX_WAIT_HOURS: Final = 24
# A routine's Ask card waits at least this long, however soon the next run is (owner, 2026-12-22: a 5-minute page
# watch gave you under 5 minutes to answer). The routine's own next run waits with it.
ROUTINE_ASK_MIN_WAIT_MINUTES: Final = 60
ROUTINE_PROPOSALS_OPEN_PER_BOT_MAX: Final = 5
# Gigs (owner, 2026-11-15): a routine or page watch of a bot waits while one of its Ask cards about a click, typing or
# a key is younger than this, so the card's Allow still finds the page it asked about.
ROUTINE_SCREEN_HOLD_MINUTES: Final = 30
# A routine the bot finished (owner, 2026-11-11, docs/plans/2026-11-11-roost-routine-finish.md): paused and deleted
# by the scheduler after this many days unless the user resumes it; its reason is one short sealed line.
ROUTINE_FINISHED_KEEP_DAYS: Final = 7
ROUTINE_FINISHED_REASON_MAX: Final = 200
REPORT_HEADLINE_MAX: Final = 80
REPORT_TEXT_MAX_CHARS: Final = 8000
REPORT_QUIET_SENTINEL: Final = "[nothing new]"
# A line before the sentinel that only says what the bot is checking ("Checking the Deduci chat.", "Revisando…")
# keeps the reply quiet (owner, 2026-11-07): a short line whose first word is a gerund, nothing more.
REPORT_NARRATION_LINE_MAX_CHARS: Final = 100
REPORT_NARRATION_WORD_ENDINGS: Final = ("ing", "ando", "iendo")
REPORTS_PER_BOT_PER_HOUR: Final = 6
# A task reminder card's answer, stored on its Report (2026-10-26): Done · Failed · Reschedule · Skip.
REMINDER_ANSWERS: Final = ("done", "failed", "rescheduled", "skipped")
REMINDER_DUE_PATTERN: Final = r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$"   # a Reschedule's new due: a local day, maybe a time
REMINDER_DUE_MAX: Final = 16
QUESTION_MAX_CHARS: Final = 500
QUESTION_ANSWER_MAX_CHARS: Final = 1000
QUESTIONS_PER_RUN_MAX: Final = 3
QUESTIONS_OPEN_PER_BOT_MAX: Final = 20
QUESTION_ANSWERS_IN_PROMPT: Final = 5
REMINDER_LATE_GRACE_SECONDS: Final = 21_600
REMINDER_LOOKBACK_HOURS: Final = 48
REMINDER_LOOKAHEAD_DAYS: Final = 8
REMINDERS_PER_TICK_MAX: Final = 100
USAGE_RESERVE_FRACTION: Final = 0.10
PLAN_MAX_BYTES: Final = 262_144
PLAN_MAX_ITEMS: Final = 2000
PLAN_ARCHIVE_DAYS: Final = 60
PLAN_WRITES_PER_RUN: Final = 20
PLAN_PROMPT_ITEMS: Final = 15
PLAN_ID_LENGTH: Final = 6
ROUTINE_SLOT_LOOKBACK_HOURS: Final = 48   # a tick looks back this far for missed slots, never further
REPORT_LOOKUP_MESSAGES: Final = 200       # how far back a run's history looks for the message of its Report
RECONCILE_GRACE_SECONDS: Final = 120      # a finished item's run row is left this long for its after-run pass
ROUTINE_SLOT_SCAN_MAX: Final = 500        # and counts at most this many slots (a 15-minute cron has 192 in 48 h)
ROUTINE_OCCURRENCES_MAX: Final = 400      # GET /api/routines/occurrences returns at most this many run times
ROUTINE_OCCURRENCE_SPAN_DAYS_MAX: Final = 62   # and covers at most this many days (a month grid shows 42)

# Routine watch (owner, 2026-11-04, docs/plans/2026-11-04-roost-routine-watch.md): "Only run when the page changes".
# Roost itself reads the page (no model) every few minutes and queues the routine's run only when it changed.
WATCH_EVERY_MIN_MINUTES: Final = 5            # never checked more often than this
WATCH_EVERY_MAX_MINUTES: Final = 1440
WATCH_EVERY_DEFAULT_MINUTES: Final = 5
WATCH_URL_MAX: Final = 2048
WATCH_PART_MAX: Final = 120
WATCH_TAIL_LINES: Final = 12                  # the newest lines of a message pane
WATCH_CONTEXT_LINES: Final = 3                # lines kept after a line that names the part (a row's time, preview)
WATCH_HITS_MAX: Final = 3                     # at most this many such lines
# A chat list row's stamp (its time or day), which marks where the next row starts (owner, 2026-11-10).
WATCH_DAY_WORDS: Final = frozenset({
    "yesterday", "today", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "ayer", "hoy", "lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo",
})
WATCH_SNAPSHOT_MAX_CHARS: Final = 6000        # the stored part, cut to this
WATCH_CHANGE_MAX_CHARS: Final = 2000          # what the change run is told, cut to this
WATCH_READY_TIMEOUT_S: Final = 8.0
# A check that can't read the page (owner, 2026-11-10, docs/plans/2026-11-10-roost-self-healing.md): failures in a
# row fold into one "Couldn't check" run-log line; at this many the bot's chat says so once (a good read clears it).
WATCH_FAILS_STUCK: Final = 3
WATCH_NO_ROOM_NOTE_AFTER: Final = 2           # one skip for room stays quiet; from the second in a row it is a line
WATCH_STALE_TRIGGER_INTERVALS: Final = 2      # a waiting check older than this many intervals is dropped and queued again
# A routine's last error, a fixed word in ``routines.last_error_kind`` (plaintext, no user content; v47).
ROUTINE_ERROR_NO_ANSWER: Final = "no_answer"  # the computer didn't answer
ROUTINE_ERROR_NO_ROOM: Final = "no_room"      # no free computer
ROUTINE_ERROR_RUN: Final = "run_error"        # a run didn't finish
# Words in "what part to watch" that name no part ("the plumber chat" looks for "plumber").
WATCH_STOP_WORDS: Final = frozenset({
    "the", "a", "an", "my", "our", "of", "on", "in", "el", "la", "los", "las", "mi", "de", "del", "en",
    "chat", "conversation", "box", "section", "part", "page", "area",
    # what the owner asks for, never on the page (owner, 2026-11-10: "new messages from …" was never found)
    "new", "message", "messages", "from", "any", "unread", "mensaje", "mensajes", "nuevo", "nuevos", "nueva", "nuevas",
})
# A name in quotes or brackets, or a phone number, is the watched part on its own, the rest of the sentence aside
# (owner, 2026-11-10).
WATCH_QUOTED: Final = r'"([^"]+)"|“([^”]+)”|«([^»]+)»|\(([^()]+)\)|(\+?\d[\d ().-]{6,}\d)'
WATCH_PANE_ROLES: Final = frozenset({"log", "feed", "application"})   # a chat's message pane
# A part that names every chat watches the whole chat list (owner, 2026-11-11): its area by name, else the largest list.
WATCH_ALL_CHATS: Final = ("all chats", "all my chats", "all the chats", "every chat", "chat list", "all messages",
                          "all my messages", "all conversations", "todos los chats", "todos mis chats",
                          "lista de chats", "todos los mensajes")
WATCH_LIST_ROLES: Final = frozenset({"grid", "list", "listbox", "treegrid"})
# Chats in the plural with no name in the part mean every chat too ("personal one-to-one chats").
WATCH_CHATS_PLURAL: Final = frozenset({"chats", "conversations", "dms", "conversaciones"})
WATCH_PAGE_ROLES: Final = ("main", "article", "document")              # the main text, when no part is found
# Words that change on a page without anything new (a chat's "online", "typing…"), dropped before comparing.
WATCH_NOISE_WORDS: Final = ("online", "typing…", "typing...", "escribiendo…", "escribiendo...", "en línea",
                            "last seen", "últ. vez", "now", "ahora", "today", "hoy", "yesterday", "ayer")

# Chat feel (v1): the words On it shows before anything has loaded.
FIRST_LINE_ACTIVITY: Final = "reading your message"
# Run notes (owner, 2026-11-04): the bot's words between steps join the activity pill's steps, one line this long.
RUN_NOTE_MAX_CHARS: Final = 200

# Chat feel: options cards and decisions
CHOICE_OPTIONS_MIN = 2
CHOICE_OPTIONS_MAX = 4
CHOICE_QUESTION_MAX_CHARS = 300
CHOICE_OPTION_MAX_CHARS = 120
CHOICE_WHY_MAX_CHARS = 300
CHOICE_OWN_ANSWER_MAX_CHARS = 1000
DECISIONS_LIST_MAX = 200
DECISION_REUSE_MAX_DAYS = 30
# A question with one of these words is always asked again, never answered from an earlier decision.
DECISION_DANGEROUS_WORDS = ("delete", "send", "pay", "buy", "submit", "accept", "remove", "publish")
# Tapbacks: the fixed keys a reaction may carry (chat-feel Task 8).
REACTION_KEYS: Final = ("thumbs_up", "heart", "laugh", "check", "question")
# Owner, 2026-12-01: a routine run sees its own last real report, so it stops repeating it.
ROUTINE_LAST_REPORT_MAX_CHARS: Final = 1200
ROUTINE_LAST_REPORT_SCAN: Final = 20   # run-log messages read back to find it

# A failing routine reports once per streak (owner, 2026-12-21): runs read to find the last one that ended.
ROUTINE_FAILING_LOOKBACK = 10
