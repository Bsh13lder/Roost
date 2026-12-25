"""Bots (fields, avatars, the models check), rooms and the gate."""

from __future__ import annotations

from typing import Final

# ---------------------------------------------------------------------------
# Bots — field rules shared by the HTTP API and suggest_bot
# ---------------------------------------------------------------------------

BOT_NAME_PATTERN = r"^[\w][\w .\-]{0,39}$"
AVATAR_COLOR_PATTERN = r"^#[0-9a-fA-F]{6}$"
MAX_SUGGESTIONS_PER_RUN = 3
MODEL_REASON_MAX_CHARS = 200   # why suggest_model proposes a model, shown on its Ask card
# The daily look at Anthropic's public models page for a new model (one fixed host, an anonymous GET).
MODEL_CHECK_URL = "https://platform.claude.com/docs/en/models/overview"
MODEL_CHECK_HOST = "platform.claude.com"
MODEL_CHECK_INTERVAL_S = 86_400
MODEL_CHECK_FIRST_DELAY_S = 600
MODEL_CHECK_TIMEOUT_S = 10
MODEL_CHECK_MAX_BYTES = 2 * 1024 * 1024
MODEL_CHECK_MODES = ("on", "off")
MAX_BOT_NAME_LENGTH = 40
MAX_BOT_JOB_LENGTH = 200
MAX_BOT_GROUP_LENGTH = 30   # a bot's sidebar label fits on one short line
MAX_BOT_INSTRUCTIONS_LENGTH = 4000
# Bot avatars (avatars v7, the Lensbots): eighteen Lensbot shapes. The ten ghosts (v5), the six Boxbot
# heads (redesign V1) and the S1.6 bird shapes stay valid and are stored as sent; the web draws each
# one as a Lensbot through one table (web/src/components/robot/look.ts LEGACY_SHAPE_TO_LENSBOT;
# tests/test_bot_look.py keeps the lists in step). "tall", "wide" and "round" are ghost names, head
# names and bird names at once, so AVATAR_SHAPES lists each once.
LENSBOT_SHAPES: tuple[str, ...] = (
    "mochi", "loaf", "gumdrop", "pebble", "bun", "acorn", "marsh", "dumpling", "muffs", "squish", "cub", "sprout",
    "cheeky", "tower", "helmet", "bell", "puck", "pod")
DEFAULT_LENSBOT_SHAPE: Final = "mochi"
GHOST_SHAPES: tuple[str, ...] = ("dome", "tall", "wide", "round", "droopy", "spire", "comet", "cape", "puff", "hooded")
ROBOT_HEADS: tuple[str, ...] = ("classic", "tall", "wide", "soft", "cube", "monitor")
LEGACY_AVATAR_SHAPES: tuple[str, ...] = ("round", "egg", "pear", "plump", "crest")
AVATAR_SHAPES: tuple[str, ...] = LENSBOT_SHAPES + GHOST_SHAPES + tuple(
    shape for shape in ROBOT_HEADS + LEGACY_AVATAR_SHAPES if shape not in GHOST_SHAPES)
# A bot's role (avatars v7 role looks): the job its body shows as a small emblem. Optional in the
# avatar JSON; an avatar without one counts as general (no emblem). web/src/components/robot/look.ts
# BOT_ROLES is the same list.
BOT_ROLES: tuple[str, ...] = ("general", "tasks", "code", "seo", "money", "social", "research", "writer")
# The screen's signal style. Still accepted and stored (an older client or template file sends it);
# a ghost has no screen, so the web no longer draws it.
ROBOT_SCREENS: tuple[str, ...] = ("glow", "pixel", "signal")
DEFAULT_ROBOT_SCREEN: Final = "glow"
# A new bot with no colour chosen takes the first of these no teammate wears
# (web/src/components/robot/palette.ts BOT_DEFAULT_COLORS is the same list).
BOT_DEFAULT_COLORS: tuple[str, ...] = (
    "#8b5cf6", "#3b82f6", "#14b8a6", "#22c55e", "#f97316", "#ec4899", "#ef4444", "#eab308", "#6366f1", "#84cc16",
)
# S1 D3 (Ruling 29): the main bot creates at most this many new bots per request.
MAX_BOTS_CREATED_PER_RUN = 3
# A bot's own picture on its robot's screen (redesign P1, the avatar editor's Upload). The web
# shrinks a picture to 256 px first, which is far under this.
AVATAR_PICTURE_MAX_BYTES = 512 * 1024

# ---------------------------------------------------------------------------
# Rooms (roost/rooms/*) — D-E, spec §11 step 17
# ---------------------------------------------------------------------------

ROOM_MIN_MEMBERS = 2
ROOM_MAX_MEMBERS = 6
MAX_ROOM_NAME_LENGTH = 40

# ---------------------------------------------------------------------------
# Gate (roost/talk/gate.py) — M1 D3/D4, spec §4.4
# ---------------------------------------------------------------------------

# Spec §4.4: a run that read outside content creates at most this many records (owner, 2026-11-03: was 3; a bot
# that does what you ask adds a whole list); past it the next one is refused.
MAX_TAINTED_CREATES_PER_RUN = 50
# The most links a run carries down a handoff chain (the user's own come first).
LINK_SCOPE_MAX_URLS = 500
# W6/W7 (owner, 2026-10-24): a run of your own new chat messages (1:1, no new outside content read yet, even when
# the chat's older history is tainted) opens any safe web address with no Open card, and its computer may browse
# the sites it opened that way. For opening sites only: the run's taint still rules everything else.
FRESH_RUN_OPENS_ANY_SITE: Final = True
# Well-known sites the user may name in plain words ("sign in to Google") in a guarded run: the word
# opens that site's own hosts and their subdomains, never anything else (link_scope.named_site_entries).
NAMED_SITES: Final = {
    "google": ("google.com",), "gmail": ("google.com",), "youtube": ("youtube.com", "google.com"),
    "github": ("github.com",), "microsoft": ("microsoft.com", "live.com", "microsoftonline.com"),
    "outlook": ("live.com", "microsoftonline.com", "office.com"), "apple": ("apple.com",),
    "icloud": ("icloud.com", "apple.com"), "amazon": ("amazon.com", "amazon.es"),
    "linkedin": ("linkedin.com",), "instagram": ("instagram.com",), "facebook": ("facebook.com",),
    "twitter": ("x.com", "twitter.com"), "upwork": ("upwork.com",), "notion": ("notion.so",),
    "slack": ("slack.com",), "reddit": ("reddit.com",), "dropbox": ("dropbox.com",),
    "paypal": ("paypal.com",), "wikipedia": ("wikipedia.org",),
    # Owner, 2026-10-23: messengers and everyday sites, plus "whatsup", the way the owner writes WhatsApp.
    "whatsapp": ("whatsapp.com",), "whatsup": ("whatsapp.com",), "telegram": ("telegram.org", "t.me"),
    "discord": ("discord.com",), "tiktok": ("tiktok.com",), "pinterest": ("pinterest.com",),
    "fiverr": ("fiverr.com",), "etsy": ("etsy.com",), "ebay": ("ebay.com", "ebay.es"),
    "spotify": ("spotify.com",), "netflix": ("netflix.com",), "canva": ("canva.com",),
    "figma": ("figma.com",), "trello": ("trello.com",), "zoom": ("zoom.us",), "airbnb": ("airbnb.com",),
    "booking": ("booking.com",), "chatgpt": ("chatgpt.com", "openai.com"), "grok": ("grok.com",),
    "wallapop": ("wallapop.com",), "idealista": ("idealista.com",),
}
