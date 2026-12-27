"""Computer use (C3): the look-and-act loop on a bot's Linux computer."""

from __future__ import annotations

from typing import Final

from roost.constants.core import MAX_RUN_SECONDS
from roost.constants.google import MAIL_FILES_PROMPT_MAX
from roost.constants.media import BOT_FILES_PROMPT_MAX, CHAT_FILES_PROMPT_MAX

# ---------------------------------------------------------------------------
# Computer use (C3) (docs/plans/2026-10-22-roost-computers-c3.md)
# ---------------------------------------------------------------------------
CU_TOOLS: Final = ("look", "wait_ready", "scroll", "click", "type", "press_key", "open_app",
                   "list_tabs", "switch_tab", "close_tab",      # these three: B1, 2026-10-23
                   "read_text", "read_pdf",                     # fast pages, 2026-10-26
                   "hear_voice",                                # owner, 2026-12-26: a voice message on a page
                   "use_saved_login",                           # owner, 2026-11-05: the browser's saved login
                   "use_vault_password",                        # owner, 2026-11-08: Vault: passwords, on your Yes
                   "use_certificate",                           # owner, 2026-12-03: Vault: certificates, on your Yes
                   "send_screenshot",                           # owner, 2026-11-05: your chat gets the screen
                   "upload_picture",                            # owner, 2026-12-05: your chat picture, on your Yes
                   "upload_file")                               # 2026-12-19: any file in this chat, on your OK
CU_ACT_TOOLS: Final = frozenset({"click", "type", "press_key"})
CU_VIEW_MAX_W: Final = 1280
CU_VIEW_MAX_H: Final = 800
CU_JPEG_QUALITY: Final = 60
CU_IMAGE_MAX_BYTES: Final = 350_000
CU_CROP_PAD_PX: Final = 24
CU_CROP_MAX_W: Final = 480
CU_CROP_MAX_H: Final = 200
CU_CROP_MAX_BYTES: Final = 60_000
CU_MASK_FILL: Final = (128, 128, 128)            # the grey painted over field boxes
CU_LOOK_TARGETS_MAX: Final = 60
CU_LOOK_TEXT_CHARS: Final = 3000
CU_GLANCE_TEXT_CHARS: Final = 800               # fast pages: the page text an act's glance carries (read_text reads more)
CU_GLANCE_TARGETS_MAX: Final = 30               # the controls an act's glance lists (a look lists CU_LOOK_TARGETS_MAX; tokens, 2026-11-07)
CU_AREAS_MAX: Final = 8                          # fast pages: readable areas a look lists for read_text
CU_AREA_MIN_CHARS: Final = 40                    # an area with less text than this is not listed
CU_READ_TEXT_CHARS: Final = 8000                 # read_text: characters per call (start= reads on)
CU_READ_FIND_MAX: Final = 80                     # read_text: the longest find words
CU_READ_FIND_HITS_MAX: Final = 20                # read_text: matches shown for find
CU_READ_FIND_CONTEXT: Final = 2                  # read_text: lines shown before and after each match
CU_PDF_MAX_BYTES: Final = 15_000_000             # read_pdf: the largest PDF the bot's browser fetches into memory
CU_PDF_PAGES_MAX: Final = 50                     # read_pdf: pages read from one PDF
CU_PDF_PARSE_TIMEOUT_S: Final = 20.0             # read_pdf: how long reading one PDF may take
CU_FETCH_CHUNK_BYTES: Final = 1_000_000          # read_pdf: bytes per IO.read from the browser's stream
CU_BLOB_B64_CHUNK: Final = 0x8000                # read_pdf: bytes per String.fromCharCode run when a blob: PDF is base64'd in the page
CU_HEAR_RATE: Final = 16_000                     # hear_voice: samples per second the page hands over
CU_HEAR_MAX_S: Final = 300                       # hear_voice: how much of one voice message is heard
CU_HEAR_FILE_MAX_BYTES: Final = 5_000_000        # hear_voice: the largest sound file the page may decode
CU_HEAR_START_POLL_S: Final = 0.25               # hear_voice: how often the page is asked what plays
CU_HEAR_START_POLLS: Final = 40                  # hear_voice: about 10 s for a message to load and start
CU_PLAY_WORDS: Final = frozenset({"play", "listen", "reproducir", "escuchar"})   # a play button's own words
# Owner, 2026-11-03: longer work on the screen (was 60 looks, 40 acts, 90 steps, 1200 s, 2 tries).
CU_MAX_LOOKS_PER_RUN: Final = 200
CU_MAX_ACTS_PER_RUN: Final = 120
CU_MAX_MODEL_STEPS: Final = 250                  # replaces MAX_STEPS once a run has used a screen tool
CU_RUN_DEADLINE_S: Final = MAX_RUN_SECONDS       # the run's own wall time (the turn's timeout) bounds the loop
CU_TRIES_PER_TARGET: Final = 4                   # each try after a miss looks again first (session.after_miss)
CU_READY_TIMEOUT_S: Final = 10.0
CU_READY_STABLE_MS: Final = 500
CU_READY_PROBE_W: Final = 160
CU_READY_PROBE_H: Final = 100
CU_READY_DIFF_MAX: Final = 0.01                  # share of probe pixels that may differ
CU_READY_POLL_MS: Final = 100
CU_BOX_TOLERANCE_PX: Final = 8
CU_TYPE_MAX_CHARS: Final = 5000                # owner, 2026-11-01: Upwork's cover letter limit
# Owner, 2026-11-01: ``type`` pastes the whole text at once (roost/desk/box_text.py ``paste_text``), so a line break
# or a tab is text, never a key; every other control character is refused.
CU_TYPE_TEXT_CONTROLS: Final = frozenset({"\n", "\t"})
# Owner, 2026-10-27: typing replaces what a box holds, and the box is read back afterwards (roost/desk/box_text.py).
CU_BOX_TEXT_MAX_CHARS: Final = 2 * CU_TYPE_MAX_CHARS   # the longest box text read back (a draft on a Send card too)
# The Send card (owner, 2026-11-03): every box a run typed into shows as a row named by the box's label.
CU_DRAFT_BOXES_MAX: Final = 8                  # the newest boxes a run typed into that a Send card shows
CU_DRAFT_LABEL_MAX_CHARS: Final = 60           # a box's label as its row's name
CU_TYPE_TRIES: Final = 2                               # typing again once when the box doesn't hold the text
CU_SEARCH_TEXT_MAX: Final = 100
CU_TYPE_APPROVED_MIN_CHARS: Final = 3          # shorter typed text must be a whole message or line of yours
CU_EXPECT_MAX_CHARS: Final = 120
CU_TARGET_TEXT_MAX: Final = 120
# A checkbox or radio this small (an sr-only 1x1 input, owner 2026-11-04) is aimed at through its label's box.
CU_HIDDEN_CONTROL_PX: Final = 2
CU_LABEL_SHOWN_CHARS: Final = 80
# The computer card (docs/plans/2026-10-23-roost-computer-card.md): a computer_step frame's line is cut to this,
# and the snapshot keeps each bot's current run's newest steps (in memory only).
COMPUTER_STEP_LINE_MAX: Final = 120
COMPUTER_STEPS_KEPT: Final = 40
# A finished run's steps stay too (one per chat, the newest), so a restarted phone still shows the kept card.
COMPUTER_KEPT_RUNS_PER_BOT: Final = 5
RUN_STEPS_KEPT: Final = 60          # the activity pill: a bot's current run's newest steps in the live snapshot
# Keeping the cache warm (docs/plans/2026-11-09-roost-tool-groups.md §4, 2026-11-10): the prompt cache's prefix is
# tools → system → messages, so the tool list never shrinks mid-run, a thread's recent groups start loaded, and old
# tool results fold to a stub in batches (one cache break per batch, not one per step).
RECENT_GROUP_RUNS: Final = 3                    # a thread's last runs whose used tool groups its next run starts with
RECENT_GROUP_THREADS: Final = 500               # threads the runner keeps recent groups for (in memory, oldest dropped)
COMPACT_AFTER_STEPS: Final = 12                 # a tool result with this many results after it may fold to a stub
COMPACT_BATCH_STEPS: Final = 10                 # the fold moves in batches of this many results
COMPACT_KEEP_RESULTS: Final = 3                 # the newest results always stay whole
COMPACT_MIN_CHARS: Final = 400                  # a shorter result (an error, an id, "Done") never folds
COMPACT_STUB_TITLE_MAX: Final = 80              # a folded page's stub keeps this much of its title
COMPACT_STUB_URL_MAX: Final = 120               # and this much of its address
# fetch_text (owner, 2026-11-11, research B: docs/plans/2026-11-11-roost-research-reading.md): a page's main text
# fetched through the bot's own browser network without moving its tab, extracted without menus and footers.
FETCH_TEXT_MAX_BYTES: Final = 5_000_000          # the largest page fetched into memory
FETCH_TEXT_TIMEOUT_S: Final = 20.0               # the fetch, and then the extraction, each at most this long
FETCH_TEXT_MIN_CHARS: Final = 200                # less main text than this is a script-only page: use open_page
FETCH_TEXT_MAX_CHARS: Final = 200_000            # the extracted text kept for paging and find
FETCH_TEXT_TITLE_MAX: Final = 200                # a page title's length in the result's header
FETCH_TEXT_URL_MAX: Final = 2048                 # the longest address the tool takes
FETCH_TEXT_SNIFF_BYTES: Final = 2048             # how far into the bytes an HTML tag is looked for
FETCH_TEXT_LINKS_MAX: Final = 50                 # links of the article kept for the run's link scope
CU_SCROLL_MAX_NOTCHES: Final = 25               # fast pages: one scroll call (sent in pieces, below)
CU_SCROLL_NOTCHES_PER_INPUT: Final = 10         # one scroll input: the keeper and roost-input's MAX_NOTCHES
CU_SCROLL_DEFAULT_NOTCHES: Final = 5
CU_MOVE_STEPS: Final = 8
CU_MOVE_STEP_MS: Final = 12
CU_TYPE_DELAY_MS: Final = 35
CU_INPUT_TIMEOUT_S: Final = 10.0                 # roost-input's budget for one input, plus typing time below
CU_TYPE_TIMEOUT_FACTOR: Final = 2.0              # typing gets this many times CU_TYPE_DELAY_MS per character
CU_INPUT_TIMEOUT_GRACE_S: Final = 5.0            # the keeper waits this much longer than roost-input, the desk longer still
CU_WINDOW_MATCH_PX: Final = 24                   # how far xdotool's view of the bot's window may differ from CDP's
CU_INPUT_MAX_PER_SECOND: Final = 10
CU_KEYS: Final = {                               # model's name -> xdotool keysym; nothing else is accepted
    "Enter": "Return", "Tab": "Tab", "Shift+Tab": "ISO_Left_Tab", "Escape": "Escape", "Backspace": "BackSpace",
    "Delete": "Delete", "ArrowUp": "Up", "ArrowDown": "Down", "ArrowLeft": "Left", "ArrowRight": "Right",
    "PageUp": "Page_Up", "PageDown": "Page_Down", "Home": "Home", "End": "End", "Space": "space",
    "Back": "XF86Back",                           # the browser's Back (2026-10-25): a keysym, no modifier
}
# Owner, 2026-11-05: a key that only closes a pop-up runs with no fresh look (still through the gate as usual).
CU_LOOK_FREE_KEYS: Final = frozenset({"Escape"})
CU_CLOSERS_SHOWN_MAX: Final = 3                # a covered click names at most this many of the dialog's close buttons
CU_BLIND_SCROLLS_MAX: Final = 3                # scrolls in a row without a look; the next one asks for a look (2026-10-25)
CU_TARGET_KINDS: Final = ("button", "link", "tab", "checkbox", "radio", "option", "menuitem", "row", "field", "any")
# Amendment 2026-10-21 (user): Browsing actions do NOT ask by default; "browsing" is an ordinary opt-in topic,
# so no topic asks by default and there is no opt-out word.
DEFAULT_ASK_TOPICS: Final = frozenset[str]()
CU_APPROVED_MESSAGES_MAX: Final = 500            # your newest messages in the chat that typed text may quote
CU_APPROVED_CARDS_MAX: Final = 50                # answered cards in the chat whose approved text may be typed again
# Owner, 2026-11-05: a site a routine names joins its fence once its bot opened that site from your own chat lately.
ROUTINE_CHAT_SITE_DAYS: Final = 30               # how far back such an open counts
ROUTINE_CHAT_SITE_ROWS: Final = 500              # the newest such opens read per run
ROUTINE_CHAT_SITE_REASONS: Final = ("fresh_open", "owner_site")   # gate reasons that mean your own chat opened it
# --- Tabs and sign-in (docs/plans/2026-10-23-roost-tabs-signin-flow.md) ---
# A new tab on one of these hosts (or a subdomain) stays open while the guards are armed: a sign-in popup.
SECRET_FIELD_KINDS: Final = ("password", "code")   # B3: what ask_secret_field may ask the owner to type
SECRET_VALUE_MAX_CHARS: Final = 256               # B3: the masked field's longest value
# Owner, 2026-12-01: a password card also shows the page's one email or user-name box, in these fixed words.
NAME_FIELD_KINDS: Final = ("email", "username")
NAME_FIELD_EMAIL_WORDS: Final = ("email", "e-mail", "correo")   # a name box's label that means an email
# Vault: passwords (docs/plans/2026-11-08-roost-vault-passwords.md): the longest site, user name and password
VAULT_HOST_MAX_CHARS: Final = 253
VAULT_USERNAME_MAX_CHARS: Final = 254
VAULT_PASSWORD_MAX_CHARS: Final = SECRET_VALUE_MAX_CHARS
CU_TABS_MAX: Final = 30                          # list_tabs shows at most this many; a tab number is 1..this
CU_RUN_TABS_MAX: Final = 4                       # D5: past this many tabs, a run closes the oldest one it opened
CU_FIRST_TAB_WAIT_S: Final = 3.0                 # D5: a Brave just started gets this long to show its first tab
CU_FIRST_TAB_POLL_S: Final = 0.25
SIGN_IN_POPUP_HOSTS: Final = (
    "accounts.google.com", "appleid.apple.com", "login.microsoftonline.com", "login.live.com",
)
# --- Full computer, Step 1 (docs/plans/2026-10-23-roost-full-computer.md): the whole screen, any window ---
SAVED_LOGIN_POPUP_WAIT_S: Final = 0.4           # use_saved_login: the browser's saved-login list opens after focus
CU_FREE_ACT_TOOLS: Final = frozenset({"open_app", "switch_tab", "close_tab", "use_saved_login", "use_vault_password",
                                     "use_certificate", "upload_picture", "upload_file"})   # acts with no page to resolve: free inside the computer (D1)
# A card's Yes re-runs these on the bot's computer (ScreenReruns): the page acts, and the two Vault tools whose own
# card Roost carries out itself (a login typed, a certificate installed).
CU_CARD_RERUN_TOOLS: Final = CU_ACT_TOOLS | frozenset({"use_vault_password", "use_certificate", "upload_picture",
                                                       "upload_file"})
CU_UPLOAD_PICTURES_MAX: Final = 12               # upload_picture: the newest pictures you sent in the chat it numbers
CU_UPLOAD_BOX_MAX_CHARS: Final = 200             # the card's File box row (the box's words)
# upload_file: a number in the run's file list (yours, then bots' fetched files, then kept mail attachments)
CU_UPLOAD_FILES_MAX: Final = CHAT_FILES_PROMPT_MAX + BOT_FILES_PROMPT_MAX + MAIL_FILES_PROMPT_MAX
CU_UPLOAD_ACCEPT_MAX_CHARS: Final = 80           # upload_file: a file box's accept list, as "only takes …" shows it
CU_UPLOAD_FILE_ROW_MAX_CHARS: Final = 200        # upload_file: the card's File row (your file's name, kind and size)
CU_OPEN_APPS: Final = ("browser", "files", "terminal", "images")    # open_app's fixed apps (roost-input mirrors)
CU_APP_NAME_RE: Final = r"[a-z0-9][a-z0-9+.-]{1,62}"               # an installed package's name, as open_app takes it
CU_OPEN_APP_WHY_MAX: Final = 200                 # open_app's optional reason
CU_APP_LABELS: Final = {"browser": "the browser", "files": "Files", "terminal": "Terminal", "images": "Images"}
CU_BROWSER_WINDOWS_MAX: Final = 16               # Brave windows roost-input's `browsers` lists (each blacked out)
CU_DESKTOP_SETTLE_S: Final = 1.0                 # wait_ready on the desktop: one short pause, no page to watch
CU_RERUN_SETTLE_S: Final = 1.0                   # an approved re-run that had to bring Brave up waits this first
CU_CONSENT_SETTLE_S: Final = 1.0                 # after Roost closes a cookie notice, before the look reads the page
SIGN_IN_REOPEN_READY_S: Final = 15.0   # owner, 2026-12-02: a card's page reopened in a new tab settles this long at most
CU_TWIN_SHIFT_MAX_PX: Final = 48                 # a redrawn control's twin must sit this close to where it was
CU_SCREEN_GRAB_TIMEOUT_S: Final = 8.0            # one whole-screen grab through the VNC relay, handshake included
CU_SCREEN_NAME_MAX: Final = 256                  # the longest desktop name a grab accepts from the server
CU_SCREEN_RECTS_MAX: Final = 4096                # rectangles in one framebuffer update
CU_SCREEN_CUT_TEXT_MAX: Final = 1_000_000        # a server cut text the grab skips; anything longer fails it
# --- Money words (docs/plans/2026-11-27-roost-money-words.md, owner 2026-11-27) ---
CREDITS_PER_ACT_MAX: Final = 30                  # M1: a send that costs more of a site's own credits than this asks
CREDIT_NOUNS: Final = (                          # a site's own credits: a count with one of these is not money (M1)
    "connects", "connect", "credits", "credit", "coins", "coin", "tokens", "token", "creditos", "credito",
)
# Currency marks (round 3, 2026-11-27): symbols match next to a number as written; the letter marks (codes, words
# and "kr" / "zł") match as whole words in any case, except CURRENCY_CODES_EXACT ("try 2 more" is no lira).
CURRENCY_SYMBOLS: Final = ("US$", "MX$", "C$", "A$", "R$", "$", "€", "£", "¥", "₹", "₺", "₩", "₽")
CURRENCY_CODES: Final = (
    "EUR", "USD", "GBP", "MXN", "CAD", "AUD", "CHF", "JPY", "PLN", "BRL", "SEK", "NOK", "DKK", "INR", "ARS", "COP",
    "CLP", "kr", "zł",
)
CURRENCY_CODES_EXACT: Final = ("TRY",)
CURRENCY_WORDS: Final = (
    "dollars", "dollar", "euros", "euro", "pounds", "pound", "dólares", "dolares", "dólar", "dolar", "libras",
    "libra", "pesos", "peso",
)
CREDITS_GAP_WORDS: Final = 2                    # words allowed between a count and its credit noun
MONEY_AMOUNTS_MAX: Final = 8                     # the amounts a control keeps: its own first, then its dialog's last
MONEY_AMOUNTS_SEP: Final = " · "
# Payment widgets' frame hosts (a host or its subdomains): such a frame in a form or dialog makes its clicks pay.
PAYMENT_FRAME_HOSTS: Final = (
    "stripe.com", "adyen.com", "adyenpayments.com", "paypal.com", "braintreegateway.com", "braintree-api.com",
    "checkout.com", "klarna.com", "klarnaservices.com", "squareup.com", "square.site", "mollie.com", "paddle.com",
    "pay.google.com", "applepay.cdn-apple.com", "razorpay.com", "mercadopago.com", "mercadopago.com.ar",
    "mercadopago.com.mx", "mercadopago.com.br", "mercadolibre.com",
)
MONEY_CONTEXT_MAX_CHARS: Final = 200_000       # a dialog's text read for amounts (round 4: the whole of any real one)
