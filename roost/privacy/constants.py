"""The privacy pass's fixed values (docs/plans/2026-11-14-roost-privacy-pass.md)."""

from __future__ import annotations

from typing import Final

PRIVACY_ENV: Final = "ROOST_PRIVACY"
PRIVACY_MODES: Final = ("on", "off")           # on: every model call hides contact details and account numbers
PLACEHOLDER_OPEN: Final = "⟦"
PLACEHOLDER_CLOSE: Final = "⟧"
# What a page's own look-alike brackets become, so text from outside can never pose as a placeholder.
DEFUSED_OPEN: Final = "["
DEFUSED_CLOSE: Final = "]"
# A look-alike code in outside text ("[person 3]", "【person 3】") gets this mark before its number ("[person #3]"), so
# a page can't hand the model a code that reveals when copied (final review of names you choose, 2026-12-19).
DEFUSED_NUMBER_MARK: Final = "#"
# Brackets a model may write a placeholder with ("[person 3]"): any open and close pair around "<kind> <n>" shows the
# real value only when the true placeholder was given to the model in that request (names you choose, 2026-12-19).
LOOKALIKE_OPENS: Final = ("[", "【", "〔", "⟦")
LOOKALIKE_CLOSES: Final = ("]", "】", "〕", "⟧")
# Ends the hidden system text when a listed name with a note is in the request: "⟦person 3⟧ is the user's lawyer".
NOTES_LINE_LEAD: Final = "Who the hidden names are: "
PRIVATE_KINDS: Final = ("email", "iban", "card", "id", "phone", "address", "business", "person")   # order wins overlaps
NAME_KINDS: Final = frozenset({"person", "business", "address"})   # found by listed names and the address finder
# Name kinds hidden whether or not they are listed (the address finder runs on every text); a person or business is
# hidden only while it is listed (What was hidden lists only these and listed names).
UNLISTED_HIDDEN_KINDS: Final = frozenset({"address"})
PLACEHOLDER_MAX_CHARS: Final = 16              # "⟦email 999⟧" and more: streamed text is held this long at most
PHONE_DIGITS_MIN: Final = 9                    # fewer is a date, a time or a small number
PHONE_DIGITS_MAX: Final = 15                   # the ITU limit
INTL_PHONE_DIGITS_MIN: Final = 8               # after a "+", a country code and a short number
DNI_LETTERS: Final = "TRWAGMYFPDXBNJZSQVHLCKE"
NIE_PREFIXES: Final = "XYZ"
IBAN_MODULUS: Final = 97
# Private mode (privacy P4, schema v49 ``bots.private_mode``): a run sends only this many of the newest messages, no
# chat summary and no memories, and nothing after the run asks a model about the chat.
PRIVATE_HISTORY_MESSAGES: Final = 12
PRIVATE_MEMORY_TEXT: Final = (
    "Private mode is on: your memories are not shown and nothing from this chat is saved for later. Call recall "
    "only when the user asks you to remember something, and save with remember only when they ask you to."
)
CARD_DIGITS_MIN: Final = 13
CARD_DIGITS_MAX: Final = 19
UK_PHONE_DIGITS: Final = 11                    # 07700 900123
IBAN_CHARS_MIN: Final = 15
IBAN_CHARS_MAX: Final = 34
# "logo@2x.png" is a picture's name, not an address.
FILE_EXTENSIONS: Final = frozenset({"png", "jpg", "jpeg", "gif", "webp", "svg", "avif", "ico", "bmp", "heic"})
# A bare run of digits counts as a phone number only right after one of these words.
PHONE_CUES: Final = ("tel", "tlf", "telf", "teléfono", "telefono", "phone", "mobile", "cell", "móvil", "movil",
                     "whatsapp", "call", "llama", "llamar", "llámame", "llamame")
# Street addresses (Spanish via words and English street suffixes).
ADDRESS_VIA_WORDS: Final = ("calle", "c/", "avda.", "avda", "avenida", "plaza", "pza.", "pza", "paseo", "ronda",
                            "camino", "travesía", "travesia")
ADDRESS_STREET_SUFFIXES: Final = ("street", "st", "road", "rd", "avenue", "ave", "lane", "ln", "drive", "square")
# Suffixes that are also everyday words or short forms ("3 Big Way"): an address only when written capitalised and
# followed by a comma or a UK postcode ("12 Abbey Way, London").
ADDRESS_SHORT_SUFFIXES: Final = ("way", "dr", "sq")
ADDRESS_NAME_WORDS_MAX: Final = 4              # words in a street's name
# Private names (docs/plans/2026-12-04-roost-private-names-design.md).
PRIVATE_NAMES_MAX: Final = 500
# Every model call reads the listed names and the Find names switch: each is kept this long per user (the privacy
# routes forget it at once when you change it).
PRIVACY_SOURCES_CACHE_S: Final = 5.0
NAME_MAX_CHARS: Final = 80
NAME_VARIANTS_MAX: Final = 10
NAME_SUGGESTIONS_MAX: Final = 200              # open suggestions kept per user (the oldest drops first)
NAME_NOTE_MAX_CHARS: Final = 40                # a listed name's one-line note
NAME_SUGGEST_MIN_CHARS: Final = 2
SUGGESTED_TURNS_KEPT: Final = 500              # your messages the finder already suggested from, kept in memory
LISTED_KINDS: Final = ("person", "business")   # what a user may list; "address" is found, never listed
# Tool results that carry outside text (web pages, search results, a helper's report): never the user's own text, so
# the local name model never reads them (listed names are still hidden there).
WEB_RESULT_TOOLS: Final = frozenset({"web_search", "fetch_text", "open_page", "look", "read_text", "read_pdf", "hear_voice",
                                     "list_tabs", "send_helpers"})
UNTRUSTED_PAGE_OPEN: Final = "<untrusted_page"
UNTRUSTED_PAGE_CLOSE: Final = "</untrusted_page>"
# The local name model (private names, Task 5; docs/plans/2026-12-04-roost-private-names.md "Benchmark results"):
# knowledgator/gliner-pii-base-v1.0 (Apache-2.0), its published UINT8 ONNX file and tokenizer, run with ONNX Runtime.
NAME_FINDER_ENV: Final = "ROOST_NAME_FINDER"   # "fake": a FakeDetector (tests and the scripted gateway)
NAME_FINDER_FAKE: Final = "fake"
NAME_FINDER_FAKE_NAMES: Final = (("Marta Quintero", "person"), ("Calle del Pez 7", "address"))   # made up
NAME_FINDER_MODEL: Final = "knowledgator/gliner-pii-base-v1.0"
NAME_FINDER_REVISION: Final = "61726e0ad791dcab3e29339bbec3ad42ded65641"
NAME_FINDER_URL: Final = "https://huggingface.co/{model}/resolve/{revision}/{path}"
# (the file's name in the models folder, its path in the model's repo, its size in bytes)
NAME_FINDER_FILES: Final = (
    ("model.onnx", "onnx/model_quint8.onnx", 196757174),
    ("tokenizer.json", "tokenizer.json", 8649232),
)
NAME_FINDER_SHA256: Final = {
    "model.onnx": "0514c8fd86d0513ce5351a3267f132b57d5bcd8f99a90d43cde1228092881d19",
    "tokenizer.json": "ee028763434d18611c1c36356ea1d050e90a9fa94ede57fac48b39f85f818ad1",
}
NAME_FINDER_DIR: Final = "models/name-finder"   # under the data folder
NAME_FINDER_LABELS: Final = (("person", "person"), ("address", "address"))   # (the model's label, the kind)
NAME_FINDER_THRESHOLD: Final = 0.5
NAME_FINDER_MAX_WIDTH: Final = 12              # words in one span (the model's max_width)
NAME_FINDER_CHUNK_WORDS: Final = 200           # words scored in one pass
NAME_FINDER_MAX_TOKENS: Final = 512            # the encoder's positions; a longer chunk is split in half
NAME_FINDER_WORD_MAX_CHARS: Final = 60         # a longer "word" (a pasted key, a hash) is never scored
NAME_FINDER_CACHE_ENTRIES: Final = 2000
NAME_FINDER_DOWNLOAD_CHUNK: Final = 1 << 20
# Names that are also everyday words: a model find of one is dropped when it is written in lower case or starts a
# sentence ("luz verde", "Rosa es el color…"), and kept when capitalised mid-sentence ("Dile a Rosa"). Folded.
COMMON_WORD_NAMES: Final = frozenset({
    "rosa", "paz", "luz", "sol", "mar", "pilar", "cruz", "fe", "flor", "alba", "nieves", "reyes", "rocio", "dolores",
    "consuelo", "amparo", "esperanza", "victoria", "blanca", "clara", "angeles", "mercedes", "rosario", "salvador",
    "angel", "leon", "lobo", "milagros", "estrella", "aurora", "paloma", "perla", "azucena", "violeta", "gloria",
    "rose", "grace", "hope", "faith", "joy", "may", "june", "april", "summer", "autumn", "dawn", "ivy", "lily", "ruby",
    "amber", "olive", "violet", "daisy", "jade", "holly", "heather", "robin", "sky", "sunny", "sandy", "mark", "bill",
    "will", "frank", "rich", "pat", "page", "hunter", "baker", "art", "chase", "miles", "guy", "ray", "drew",
})
SENTENCE_ENDS: Final = ".!?¡¿\n…"
# Private names, task 7: the tools whose arguments leave the Mac for the web, and what the gate says about them.
EXIT_TOOLS: Final = frozenset({"web_search", "fetch_text", "open_page"})
HIDDEN_EXIT_TEXT: Final = "That would send a private name to the web."
# Do it on a kept skip of such a search or page read: its text would only help inside a run, so nothing runs.
SKIP_WEB_READ_TEXT: Final = (
    "A search or page read only helps while the bot is working, so nothing ran. Ask the bot again in its chat."
)
