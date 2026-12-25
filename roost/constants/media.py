"""Chat pictures and the install's time zone."""

from __future__ import annotations

from typing import Final

# ---------------------------------------------------------------------------
# Chat pictures (owner, 2026-11-05; docs/plans/2026-11-05-roost-chat-pictures.md)
# ---------------------------------------------------------------------------
CHAT_MEDIA_MAX_BYTES: Final = 15 * 1024 * 1024    # one uploaded file
CHAT_MEDIA_LONG_SIDE: Final = 1568                # px: the long side after re-encoding (the model's own size)
CHAT_MEDIA_JPEG_QUALITY: Final = 85
CHAT_MEDIA_MAX_PIXELS: Final = 60_000_000         # a bigger image is refused before it is decoded
CHAT_MEDIA_PER_MESSAGE: Final = 8                 # media_ids on one message
CHAT_MEDIA_MODEL_MAX: Final = 8                   # your pictures one run shows the model (the newest)
CHAT_MEDIA_UPLOADS_PER_WINDOW: Final = 12         # loose uploads per thread ...
CHAT_MEDIA_UPLOAD_WINDOW_S: Final = 600           # ... in this many seconds
CHAT_MEDIA_CACHE: Final = "private, max-age=86400"
CHAT_MEDIA_VIDEO: Final = "video"                 # group_label of a video's frames
SCREENSHOT_CAPTION_MAX: Final = 300
SCREENSHOT_DEFAULT_CAPTION: Final = "Here's my screen."

# The install's time zone (owner, 2026-11-09, docs/plans/2026-11-09-roost-time-zone.md): the account's own
# (users.timezone, schema v45), else ROOST_TIMEZONE, else UTC.
TIMEZONE_ENV: Final = "ROOST_TIMEZONE"
TIMEZONE_FALLBACK: Final = "UTC"
TIMEZONE_NAME_MAX: Final = 64
TIMEZONE_LEGACY: Final = "Europe/Madrid"          # what an install from before v45 keeps

# Log in to Claude from the phone (owner, 2026-11-12): Settings runs the bundled CLI's ``claude auth login`` with
# pipes (roost/llm/claude_login.py). Only a link on these hosts is handed out; one sign-in at a time, gone after
# CLAUDE_LOGIN_PENDING_S; the pasted code is checked against CLAUDE_LOGIN_CODE_RE and never logged.
CLAUDE_LOGIN_ARGV: Final = ("claude", "auth", "login", "--claudeai")
CLAUDE_LOGIN_URL_HOSTS: Final = frozenset({"claude.com", "claude.ai", "platform.claude.com"})
CLAUDE_LOGIN_PENDING_S: Final = 600.0
CLAUDE_LOGIN_LINK_TIMEOUT_S: Final = 20.0      # until the CLI prints its sign-in link
CLAUDE_LOGIN_LINK_LINES_MAX: Final = 20        # lines read while looking for it
CLAUDE_LOGIN_FINISH_TIMEOUT_S: Final = 60.0    # until the CLI has traded the code and exited
CLAUDE_LOGIN_CODE_MAX: Final = 512
CLAUDE_LOGIN_CODE_RE: Final = r"[A-Za-z0-9_\-#.~]+"
CLAUDE_LOGIN_STRIPPED_ENV: Final = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")   # the subscription login only

# ---------------------------------------------------------------------------
# Files sent to bots (docs/plans/2026-12-17-roost-files-to-bots): sealed in schema v57 ``chat_files``
# ---------------------------------------------------------------------------
CHAT_FILE_MAX_BYTES: Final = 25 * 1024 * 1024     # one uploaded file
CHAT_FILES_PER_MESSAGE: Final = 10                # file_ids on one message
CHAT_FILE_NAME_MAX_CHARS: Final = 120
CHAT_FILES_PROMPT_MAX: Final = 20                 # files a run lists to the model
BOT_FILES_PROMPT_MAX: Final = 10                  # files a bot fetched from a link that a run lists after yours
CHAT_FILE_UPLOADS_PER_WINDOW: Final = 20          # loose file uploads per thread ...
CHAT_FILE_UPLOAD_WINDOW_S: Final = 600            # ... in this many seconds
FILE_TEXT_MAX_CHARS: Final = 30_000               # text returned by one read of a sent file
FILE_PDF_PAGES_PER_CALL: Final = 20               # PDF pages read from the asked page in one call
FILE_PARSE_TIMEOUT_S: Final = 20.0                # a stranger's file is parsed in a thread under this
FILE_FIND_HITS_MAX: Final = 50                    # matching lines a find returns
FILE_FIND_CONTEXT_LINES: Final = 2                # lines kept around each match
FILE_PARSE_WORKERS: Final = 2                      # threads of the file parser pool (its own, not the shared one)

# fetch_file (get it and send it to me, 2026-12-19): one file a bot downloads from a link into your chat
FETCH_FILE_MAX_BYTES: Final = CHAT_FILE_MAX_BYTES   # the same cap as a file you send
FETCH_FILE_TIMEOUT_S: Final = 60.0                  # one download, at most this long
FETCH_FILES_PER_RUN_MAX: Final = 5                  # downloads in one run (a card's Yes is not counted)
FETCH_FILE_SNIFF_BYTES: Final = 512                 # how far into the bytes an HTML page is looked for
FETCH_FILE_RUNS_TRACKED: Final = 200                # runs whose downloads are counted in memory
