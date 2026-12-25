"""What fetch_file says: fixed words that never name the file (its name and bytes came from outside)."""

from __future__ import annotations

from roost.constants import FETCH_FILE_MAX_BYTES, FETCH_FILES_PER_RUN_MAX

_MB = 1024 * 1024

TITLE = "Download a file from {host}?"
CAPTION = "Here's the file from {host}."
SENT_TEXT = "Sent the file to the chat ({kind}, {size}). It's file {n} in your list."
SENT_IN_CHAT_TEXT = "Sent the file to the chat ({kind}, {size}). It's in the chat."
ACTIVITY = "downloading a file"

ASK_ONLY_TEXT = "Downloading a file needs the owner's OK on a card; it didn't run."
BAD_ARGS_TEXT = "Not downloaded: fetch_file needs the file's link (url) and, if you like, a short name."
BAD_LINK_TEXT = "Not downloaded: that link can't be used. Only an ordinary http or https address works."
HTML_PAGE_TEXT = (
    "Not downloaded: that link gives a web page, not a file. Find the file's own download link, or read the page "
    "with fetch_text."
)
FETCH_FAILED_TEXT = (
    "Not downloaded: the site didn't hand the file over at that link (it may send you on to another address or "
    "need a sign-in). Open the page and use the file's own link."
)
TOO_BIG_TEXT = f"Not downloaded: that file is bigger than {FETCH_FILE_MAX_BYTES // _MB} MB."
TIMEOUT_TEXT = "Not downloaded: the file took too long to come. Try again later."
UNAVAILABLE_TEXT = "Not downloaded: your computer is unavailable right now."
NO_CHAT_TEXT = "Not downloaded: there's no chat to send the file to."
RUN_CAP_TEXT = (
    f"Not downloaded: that's {FETCH_FILES_PER_RUN_MAX} files in this run already. Tell the user what you sent, "
    "and they can ask for more."
)
