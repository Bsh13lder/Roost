"""Skills, steer, sign-in, teach, replies, programs, connectors, research and token usage."""

from __future__ import annotations

from types import MappingProxyType
from typing import Final

from roost.constants.core import EXEC_TIMEOUT_S
from roost.constants.talk import MAX_EXEC_COMMAND_LENGTH

# --- Skills (docs/plans/2026-10-21-roost-skills.md, schema v26) ---
SKILL_NAME_MAX: Final = 80
SKILL_USE_WHEN_MAX: Final = 200
SKILL_BODY_MAX: Final = 8000
SKILLS_PER_USER_MAX: Final = 100
SKILLS_PROMPT_BUDGET_CHARS: Final = 2000
SKILL_READS_PER_RUN_MAX: Final = 20            # owner, 2026-11-03 (was 5)
# Skill search (owner, 2026-10-31, "like LazyClaw"): search_skills answers with the best few, and the index puts the
# skills a request names first. Scores: a word in the name counts most, then Use when, then the steps.
SKILL_SEARCH_RESULTS_MAX: Final = 5
SKILL_SEARCH_QUERY_MAX: Final = 200
SKILL_SEARCH_WEIGHTS: Final = (3, 2, 1)          # name, Use when, steps
SKILL_PROPOSALS_OPEN_PER_BOT_MAX: Final = 5
TEMPLATE_SKILLS_MAX: Final = 20
# --- Steer (docs/plans/2026-10-22-roost-steer.md): a busy bot reads your new message mid-work ---
STEER_DEBOUNCE_SECONDS: Final = 1.5              # a NEW run on your messages waits until the newest is this old
STEER_DEBOUNCE_MAX_SECONDS: Final = 6.0          # ...but never longer than this in all
STEER_DEBOUNCE_OVERRIDE_MAX_SECONDS: Final = 10.0  # ROOST_STEER_DEBOUNCE_SECONDS upper bound (scripted mode only)
STEER_MAX_RESTARTS: Final = 2                    # restarts per run while nothing happened; after that it steers
STEER_TURN_PREFIX: Final = "(New message from the user while you were working.) "
# "read" for the gate, but each leaves something behind (queued work, a card): a restart would repeat it.
STEER_SIDE_EFFECT_TOOLS: Final = frozenset({"ask_bot", "suggest_bot", "suggest_model"})
STOP_GRACE_SECONDS: Final = 20.0                 # Stop waits this long for the next boundary, then cancels the run
STOP_SKIPPED_TEXT: Final = "Not run: the user pressed Stop."
STOP_DONE_LINES_MAX: Final = 8                   # the Stopped line names at most this many things done
# --- Sign-in card (docs/plans/2026-10-22-roost-signin.md, schema v27) ---
SITE_CLEAR_STORAGE_TYPES: Final = "all"          # Storage.clearDataForOrigin: cookies, local storage, IndexedDB, caches
# 2026-12-03: Brave 1.100 answers "all" with "Internal error"; the plain list a sign-in lives in is asked next.
SITE_CLEAR_FALLBACK_TYPES: Final = "cookies,local_storage,indexeddb,cache_storage,service_workers"
SITE_CLEAR_SCHEMES: Final = ("https", "http")
SITE_HOST_MAX_CHARS: Final = 253
# Two-label public suffixes a site never is: clearing one would sign the bot out of every site under it.
SITE_CLEAR_REFUSED_SUFFIXES: Final = frozenset({
    "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "com.au", "net.au", "org.au", "co.nz", "co.jp", "ne.jp",
    "com.br", "com.mx", "com.ar", "com.tr", "com.cn", "com.hk", "com.sg", "co.in", "co.za", "co.kr", "com.es",
    "github.io", "herokuapp.com", "vercel.app", "netlify.app", "pages.dev", "web.app", "firebaseapp.com",
})
SIGN_IN_WHY_MAX_CHARS: Final = 300               # request_sign_in's why
# --- Teach a task (docs/plans/2026-10-22-roost-teach.md, schema v28) ---
TEACH_STEPS_MAX: Final = 60                      # steps one teach session records; later ones are dropped
TEACH_CAPTURE_TIMEOUT_S: Final = 0.5             # how long one capture may hold a press before it is forwarded
TEACH_DESCRIPTION_MAX: Final = 200               # your optional one-line "what this is"
TEACH_LABEL_MAX: Final = 80                      # a control's label kept in a step
TEACH_TITLE_MAX: Final = 120                     # a page title kept in a step
TEACH_PATH_MAX: Final = 120                      # a URL path kept in a step (never its query or fragment)
TEACH_WORKER_AGENT: Final = "teach-skill"
# --- Replies (docs/plans/2026-10-22-roost-replies.md) ---
REPLY_QUOTE_CHARS: Final = 120                   # a reply's server-made quote of the message it answers (… included)
MESSAGE_ID_MAX: Final = 64                       # a message id a client sends (a uuid is 36)
INSTRUCTION_PROPOSALS_OPEN_PER_BOT_MAX: Final = 1
INSTRUCTION_WHY_MAX: Final = 500                 # the one-line reason on an "Update my instructions?" card
# A bot's instructions, in Markdown sections in this order (roost/bots/instruction_sections.py).
INSTRUCTION_SECTIONS: Final = ("Who you are and context", "What you do", "Rules", "Tone", "Team")
# --- Obsidian track (docs/plans/2026-10-22-roost-obsidian.md, schema v30) ---
MAX_BOT_TOPIC_TAGS: Final = 5                    # topic tags a bot may give one record
TOPIC_TAG_MAX_CHARS: Final = 32
TAG_SLUG_MAX_CHARS: Final = 30                  # "project:" + 30 fits a 40-character note tag
BOT_TAG_PREFIX: Final = "bot"                    # bot:<slug> on everything a bot writes
PROJECT_TAG_PREFIX: Final = "project"            # project:<slug> when the record is linked to a project
JOURNAL_ENTRY_MAX_CHARS: Final = 500
JOURNAL_DAY_MAX_CHARS: Final = 20_000            # one day's Markdown; a full day refuses more entries
JOURNAL_RECENT_DAYS: Final = 30                  # days the Info fold lists
JOURNAL_SEARCH_LIMIT: Final = 20
JOURNAL_SCAN_DAYS: Final = 400                   # days a search decrypts, newest first
JOURNAL_WRITE_RETRIES: Final = 3                 # a lost compare-and-swap is tried again this many times
JOURNAL_RUN_LINE_MAX_STEPS: Final = 6            # distinct steps one run's line names
VAULT_EXPORT_ROOT: Final = "Roost"               # the folder inside the grant everything goes under
VAULT_EXPORT_DEBOUNCE_S: Final = 30.0
VAULT_EXPORT_RETRY_S: Final = 70.0               # after the keeper's per-minute limit
VAULT_EXPORT_ACTOR_ID: Final = "6f1d2c3b-7a4e-4b5c-9d8e-0a1b2c3d4e5f"   # the keeper's id for export steps
VAULT_EXPORT_NAME_MAX_CHARS: Final = 80
VAULT_EXPORT_MANIFEST_MAX: Final = 5000
VAULT_EXPORT_JOURNAL_DAYS: Final = 366
VAULT_EXPORT_TRIGGERS: Final = frozenset({"tasks_changed", "notes_changed", "money_changed", "journal_changed"})
# --- Programs: a bot's own workspace (docs/plans/2026-10-22-roost-programs.md) ---
WORKSPACE_DIR: Final = "/workspace"              # the bind mount inside roost-desk-<bot_id> (roost/keeper/workspaces.py)
PROGRAM_TIMEOUT_DEFAULT_S: Final = 60
PROGRAM_TIMEOUT_MAX_S: Final = EXEC_TIMEOUT_S    # the keeper refuses more (roost/keeper/app.py)
PROGRAM_COMMAND_MAX_CHARS: Final = MAX_EXEC_COMMAND_LENGTH
PROGRAM_PATH_MAX_CHARS: Final = 512
PROGRAM_FILE_MAX_CHARS: Final = 60_000           # base64 of it stays well under Linux's 128 KiB per argument
PROGRAM_READ_MAX_CHARS: Final = 12_000           # under the keeper's 16 000-character output cut
PROGRAM_LIST_MAX_ENTRIES: Final = 200
PROGRAM_LIST_MAX_CHARS: Final = 12_000
PROGRAM_OUTPUT_TO_MODEL_CHARS: Final = 6_000     # each of stdout and stderr, first and last halves kept
PROGRAM_LINE_OUTPUT_CHARS: Final = 4_000         # the output kept in the chat's "Ran:" line
PROGRAM_CALLS_PER_RUN: Final = 30                # unapproved run_program + write_file calls in one run
PROGRAM_RUNS_REMEMBERED: Final = 500             # run ids whose counts are kept in memory
PROGRAM_FILE_OP_TIMEOUT_S: Final = 30            # write_file, read_file and list_files
# send_file (owner, 2026-12-24): a file the bot made goes to the chat, read out of the workspace in base64 pieces
# that fit the keeper's 16 000-character output cut (a multiple of 3, so a piece ends without padding).
WORKSPACE_FILE_PIECE_BYTES: Final = 11_970
SEND_FILE_MAX_BYTES: Final = 2 * 1024 * 1024      # about 180 pieces
SEND_FILES_PER_RUN_MAX: Final = 5
SEND_FILE_RUNS_TRACKED: Final = 200
# Wipe workspace: the container's tmpfs folders are emptied with /workspace, so nothing from a marked run is left.
WORKSPACE_SCRATCH_DIRS: Final = ("/tmp", "/home/desk")
PROGRAM_WIPE_TIMEOUT_S: Final = 60
# Workspace 2 (owner, 2026-11-15, docs/plans/2026-11-15-roost-workspace-2.md): background jobs in a bot's workspace.
WORKSPACE_JOBS_MAX: Final = 3                    # running at once per bot
WORKSPACE_JOB_MAX_HOURS: Final = 4               # a job still running after this is stopped at the next clean-up
WORKSPACE_JOB_CALL_TIMEOUT_S: Final = 30         # the keeper's own docker exec for start, status, stop and clean-up
# Technician final fix I2: a Claude Code job's status reads this much of its log (stream-json lines are long), so the
# summary still sees its steps; the gateway's PROGRAM_OUTPUT_TO_MODEL_CHARS bounds what reaches the model.
CLAUDE_LOG_TAIL_CHARS: Final = 64000
WORKSPACE_WIPE_ACTION: Final = "workspace_wipe"  # the audit row a finished wipe leaves (roost/programs/marks.py)
WORKSPACE_MARK_ACTION: Final = "workspace_mark"  # the audit row a tainted write leaves as it runs
# --- Connectors (docs/plans/2026-10-22-roost-connectors.md, schema v31) ---
CONNECTORS_PER_USER_MAX: Final = 30
CONNECTOR_NAME_MAX: Final = 40
CONNECTOR_PURPOSE_MAX: Final = 300
CONNECTOR_URL_MAX: Final = 300
CONNECTOR_SECRET_MAX: Final = 4096
CONNECTOR_HINT_MIN_SECRET: Final = 12       # a shorter key shows no last characters at all
CONNECTOR_HINT_CHARS: Final = 4
CONNECTOR_PREFIXES_MAX: Final = 10
CONNECTOR_PATH_MAX: Final = 1000
CONNECTOR_QUERY_KEYS_MAX: Final = 30
CONNECTOR_TIMEOUT_S: Final = 20.0
CONNECTOR_BODY_MAX_BYTES: Final = 64_000
CONNECTOR_RESPONSE_MAX_BYTES: Final = 200_000
CONNECTOR_CALLS_PER_RUN: Final = 20
CONNECTOR_RUNS_TRACKED: Final = 500         # the per-run counter forgets the oldest runs past this
CONNECTOR_AUTH_STYLES: Final = ("bearer", "header", "query")
CONNECTOR_READ_METHODS: Final = frozenset({"GET", "HEAD"})
CONNECTOR_WRITE_METHODS: Final = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CONNECTOR_DEFAULT_BEARER_HEADER: Final = "Authorization"
CONNECTOR_BLOCKED_SUFFIXES: Final = (".localhost", ".local", ".internal", ".home.arpa", ".lan", ".localdomain")
CONNECTOR_REDACTED: Final = "[key hidden]"
CONNECTOR_WHY_MAX: Final = 300
CONNECTOR_REQUESTS_OPEN_PER_BOT_MAX: Final = 3

# Research (A3, 2026-10-23): web_search reads one fixed search host, DuckDuckGo's plain HTML results page, through
# the bot's own browser. Each result's host joins the run's link scope.
WEB_SEARCH_URL: Final = "https://html.duckduckgo.com/html/"
WEB_SEARCH_HOST: Final = "html.duckduckgo.com"
WEB_SEARCH_ENGINE_HOSTS: Final = frozenset({"duckduckgo.com", "html.duckduckgo.com"})   # never a result
WEB_SEARCH_MAX_RESULTS: Final = 10
WEB_SEARCH_QUERY_MAX: Final = 300
WEB_SEARCH_TITLE_MAX: Final = 200
WEB_SEARCH_SNIPPET_MAX: Final = 400
WEB_SEARCH_HTML_MAX_CHARS: Final = 2_000_000
# Research A (owner, 2026-11-11, docs/plans/2026-11-11-roost-research-search.md): web_search asks a chain of search
# engines through ddgs in the gateway process first, in this order, and falls back to the browser path above when
# none answers. ddgs 9.16 has Google and Bing disabled upstream; tried live on 2026-11-11 only Yahoo (Bing's index)
# answered from the owner's line, so it leads and the rest stay as backups. A name the installed
# ddgs does not offer for text is skipped (roost/research/engines.py), never turned into ddgs's "auto".
WEB_SEARCH_BACKENDS: Final = ("yahoo", "brave", "duckduckgo", "mojeek", "startpage")
WEB_SEARCH_REGION: Final = "us-en"              # ddgs's default region; the query itself may be in any language
WEB_SEARCH_SAFESEARCH: Final = "moderate"
WEB_SEARCH_ENGINE_TIMEOUT_S: Final = 6.0        # one backend's answer, in its thread
WEB_SEARCH_ENGINES_BUDGET_S: Final = 12.0       # the whole chain; the next backend is not tried past it
WEB_SEARCH_PAGE_MAX: Final = 3
WEB_SEARCH_TIMES: Final = MappingProxyType({"day": "d", "week": "w", "month": "m", "year": "y"})   # ddgs's timelimit
WEB_SEARCH_SITE_MAX: Final = 253
WEB_SEARCH_CACHE_TTL_S: Final = 600.0           # 10 min: the same search in that time reads the cache (still taints)
WEB_SEARCH_CACHE_MAX: Final = 500               # entries across users; the oldest goes first

# Token usage (docs/plans/2026-11-04-roost-token-usage.md): what each model call cost, summed per user, bot,
# local day, kind and model (schema v39 ``token_usage``). Counts are metadata, never user content.
USAGE_KIND_CHAT: Final = "chat"
USAGE_KIND_ROUTINE: Final = "routine"
USAGE_KIND_HANDOFF: Final = "handoff"
USAGE_KIND_ROOM: Final = "room"
USAGE_KIND_HELPER: Final = "helper"
USAGE_KIND_BACKGROUND: Final = "background"
USAGE_KINDS: Final = (USAGE_KIND_CHAT, USAGE_KIND_ROUTINE, USAGE_KIND_HANDOFF, USAGE_KIND_ROOM, USAGE_KIND_HELPER,
                      USAGE_KIND_BACKGROUND)
USAGE_DAYS_DEFAULT: Final = 7
USAGE_DAYS_MAX: Final = 90
USAGE_COUNT_MAX: Final = 100_000_000      # one call's count above this is not believed (read as 0)
USAGE_MODEL_MAX: Final = 100              # a model id longer than this is stored cut
USAGE_RETIRED_BOT_NAME: Final = "Retired bot"
# The scripted models' fake usage per call, so tests (and the scripted E2E) can see numbers.
SCRIPTED_USAGE_INPUT: Final = 120
SCRIPTED_USAGE_OUTPUT: Final = 30
SCRIPTED_USAGE_CACHE_READ: Final = 40
SCRIPTED_USAGE_CACHE_WRITE: Final = 10

# roost_help (private names plan, task 8): the user guide's best sections for a question.
ROOST_HELP_MAX_CHARS: Final = 4000
ROOST_HELP_SECTIONS_MAX: Final = 3
ROOST_HELP_QUESTION_MAX_CHARS: Final = 500
