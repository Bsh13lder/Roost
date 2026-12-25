"""Data directories, ports and run limits."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from roost.constants.door import DOOR_PORT

# ---------------------------------------------------------------------------
# Data directories — always outside ~/Desktop (spec: Global Constraints)
# ---------------------------------------------------------------------------

DEFAULT_DATA_DIR = Path.home() / "Roost" / "data"
DEFAULT_DESKS_DIR = Path.home() / "Roost" / "desks"

# In-app update (app restructure slice 2): the published phone app lives outside the repo, mounted read-only into
# the gateway container at /mobile. `scripts/publish_mobile.sh` writes the APKs and latest.json there.
DEFAULT_MOBILE_DIR = Path.home() / "Roost" / "mobile"
CONTAINER_MOBILE_DIR = Path("/mobile")
MOBILE_LATEST_FILE = "latest.json"
MOBILE_APK_NAME_PATTERN = r"roost-[0-9.]+\+[0-9]+\.apk"
MOBILE_APK_MEDIA_TYPE = "application/vnd.android.package-archive"
MOBILE_VERSION_PATTERN = r"[0-9]+\.[0-9]+\.[0-9]+"
MOBILE_NOTES_MAX_CHARS = 200
MOBILE_LATEST_MAX_BYTES = 4096

# ---------------------------------------------------------------------------
# Ports — every listener binds 127.0.0.1 only, never 0.0.0.0
# ---------------------------------------------------------------------------

GATEWAY_PORT = 18800
KEEPER_PORT = 18801
PROXY_PORT = 18803
VOICE_PORT = 18804   # the voice service on the Mac (roost/voice_host/), docs/plans/2026-10-30-roost-voice.md

# Every listener Roost or the old LazyClaw app binds on the host — a bot's
# browser must never reach any of them, on any address. Two independent
# enforcement points share this one set: the egress proxy's resolved-
# address policy (``roost/keeper/proxy.py``) and the desk URL policy's
# pre-DNS check (``roost/desk/url_policy.py``) — see that module's
# docstring for why it still needs its own copy of this check even though
# the proxy also enforces it.
SENSITIVE_PORTS = frozenset({9222, 11434, 18789, 18790, 18791, GATEWAY_PORT, KEEPER_PORT, 18802, PROXY_PORT,
                             VOICE_PORT, DOOR_PORT})

# ---------------------------------------------------------------------------
# Run limits
# ---------------------------------------------------------------------------

# Owner, 2026-11-03: longer work. A run takes up to MAX_STEPS model steps (CU_MAX_MODEL_STEPS once it used the
# screen) and MAX_RUN_SECONDS of wall time, which is the screen loop's deadline too (CU_RUN_DEADLINE_S).
MAX_STEPS = 100
MAX_RUN_SECONDS = 2700
EXEC_TIMEOUT_S = 600   # Workspace 2 (owner, 2026-11-15): a build or test run may take minutes
PAGE_TEXT_LIMIT = 12000
OUTPUT_LIMIT = 16000

# How long `DeskBrowserPage.open_page` waits for `Page.loadEventFired`
# before giving up and reading whatever has rendered so far (contract:
# "wait Page.loadEventFired (20 s, then continue)").
PAGE_LOAD_EVENT_TIMEOUT_S = 20.0

# Final review, finding 4: `CdpClient.send` used to wait for a reply with
# no timeout at all. A hostile page whose script loops forever hangs its
# renderer, so a call like `Accessibility.getFullAXTree` (which
# `read_page` always sends) never replies -- the turn never ends, and
# every later message for that bot queues forever behind it in
# `TurnRunner._pending`. 30s is comfortably longer than any real CDP
# round-trip but short enough that a genuinely hung desk surfaces as
# `CdpClientError` (-> the existing reconnect/`DeskUnavailable` path)
# well inside `MAX_RUN_SECONDS`.
CDP_SEND_TIMEOUT_S = 30.0
# 2026-12-02: how long one tab gets to say whether it is in front. A frozen background tab never answers, and it
# cannot be the tab in front, so it counts as hidden after this instead of costing CDP_SEND_TIMEOUT_S.
FRONT_TAB_PROBE_S = 3.0
# Crashed tab recovery (docs/plans/2026-10-30-roost-voice.md §4): Gela's Brave tab was OOM-killed opening WhatsApp
# Web and never answered CDP again. A command that times out has the tab probed with Runtime.evaluate("1") for this
# long (or Inspector.targetCrashed was seen on its session); a crashed tab is closed and the address opened again in
# a fresh tab, and the call runs once more. The computer's memory limit (COMPUTER_MEMORY) does not change.
CDP_CRASH_PROBE_TIMEOUT_S = 3.0
# owner, 2026-11-04: a page call after this long asks the keeper whether the Linux computer fell asleep, and wakes it
# on a fresh connection, before any CDP goes to a frozen container (which read as a crashed tab)
DESK_WAKE_CHECK_AFTER_S = 5.0
CDP_CRASH_EVENT = "Inspector.targetCrashed"
CRASHED_TAB_RECOVERED_TEXT = "The page had crashed (the computer ran low on memory), so I opened it again in a new tab."
CRASHED_TAB_KEEPS_CRASHING_TEXT = "The page keeps crashing on this computer; it may need more memory."
# A hung browser (owner, 2026-11-06: Gela's Brave, up 7½ days, timed out every command, ~90 s per page): a command
# that times out on a tab that is not merely crashed has the browser probed (Browser.getVersion within
# CDP_CRASH_PROBE_TIMEOUT_S); one that does not answer, or a page that keeps crashing, has the Linux computer stopped
# and started again (the profile stays) and the call runs once more. At most once per this long per bot.
COMPUTER_HUNG_RESTART_COOLDOWN_S = 600.0
BROWSER_RESTARTED_TEXT = "The browser had stopped answering, so I restarted the computer and tried again."
# A tab that stops answering while the browser still does (owner, 2026-11-10, docs/plans/2026-11-10-roost-self-healing.md:
# bot 1016fb46's Page.enable timed out for 30+ minutes and the probe above said the browser was fine): this many
# failed page calls within this window count as hung too, and restart the computer under the same cooldown. Two, not
# three (2026-11-12): bot fa6711c5's hourly routine tries a page twice a run, then reports, so three never came.
DESK_UNANSWERED_STREAK: Final = 2
DESK_UNANSWERED_WINDOW_S: Final = 1200.0   # wide enough for a 5-minute watch alone (3 checks)
# The one quiet line in the bot's main chat after such a restart (kind ``computer_restart``; at most one per cooldown).
COMPUTER_RESTARTED_LINE = "My computer stopped answering, so I restarted it."

# Fix round 1, finding 4: `websockets.connect`'s own default `max_size`
# (1 MiB) is smaller than a real page's `Accessibility.getFullAXTree`
# reply routinely is -- a news front page alone commonly exceeds it. A
# reply over the limit closes the whole CDP connection (code 1009),
# wedging every later call on that bot's desk. 64 MiB covers any page
# this facade will ever read (text-only, already capped by
# PAGE_TEXT_LIMIT) with headroom to spare.
CDP_MAX_MESSAGE_BYTES = 64 * 1024 * 1024

# Fix round 1, finding 5: the keeper's own workspace/exec endpoint can
# legitimately run for up to EXEC_TIMEOUT_S (its own contractual bound)
# plus whatever it needs to notice the timeout and clean up the child
# process. The gateway's HTTP timeout for that one call must be longer
# than EXEC_TIMEOUT_S or a command that's about to finish on time looks
# exactly like a dead keeper (503) instead.
KEEPER_EXEC_CLEANUP_MARGIN_S = 15.0
KEEPER_EXEC_REQUEST_TIMEOUT_S = EXEC_TIMEOUT_S + KEEPER_EXEC_CLEANUP_MARGIN_S

# Real-desk smoke (Task 13) caught this: DELETE /desks/{bot_id} (retire)
# runs BraveLauncher.stop(), a CDP page close, and `docker rm -f`
# sequentially -- each individually bounded inside the keeper, but
# their COMBINED worst case can land close to an ordinary control-call
# timeout. The gateway's own HTTP timeout for this one call must clear
# that combined worst case with real margin, the same fix as
# KEEPER_EXEC_REQUEST_TIMEOUT_S above for a different route -- otherwise
# a retire that's about to finish on time looks exactly like a dead
# keeper and gets silently swallowed as ``DeskUnavailable``, leaving its
# desk only PARTIALLY cleaned up. Clears roost/keeper/workspaces.py's
# own _CONTAINER_REMOVE_TIMEOUT_S (60s) with margin for everything else
# around it.
KEEPER_RETIRE_REQUEST_TIMEOUT_S = 90.0

# Night 1 fix: the egress proxy's DNS resolve (`loop.getaddrinfo`) and its
# upstream TCP connect (`asyncio.open_connection`) each used to have no
# time limit at all, so a hung/blackholed target rode out the OS's own
# much longer timeout before the bot's `Page.navigate` call ever got a
# reply. Each dial-out phase gets its own short ceiling so a bad host
# surfaces as a fast 504 instead.
PROXY_RESOLVE_TIMEOUT_S = 10.0
PROXY_CONNECT_TIMEOUT_S = 10.0
