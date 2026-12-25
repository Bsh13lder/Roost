"""What fetch_text says when it can't hand the page over: fixed sentences, never a word of the page."""

from __future__ import annotations

FETCH_BLOCKED_TEXT = "Blocked: that address is not allowed."
FETCH_UNAVAILABLE_TEXT = "Your computer is unavailable right now."
FETCH_FAILED_TEXT = "Couldn't fetch that page ({why}). If it needs a sign-in or scripts, use open_page instead."
FETCH_TOO_BIG_TEXT = "That page is too large to fetch as text. Use open_page and read_text instead."
FETCH_TIMEOUT_TEXT = "That page took too long to fetch. Try again, or use open_page instead."
FETCH_PDF_TEXT = "That address is a PDF: open_page it and use read_pdf, or read_pdf on its link from a look."
FETCH_NOT_HTML_TEXT = "That address isn't a web page (no HTML came back), so there is no text to read here."
FETCH_TINY_TEXT = (
    "{host} shows almost no text without running its scripts, so fetch_text can't read it. Use open_page on the "
    "same address and read the page (or look at it) instead."
)
FETCH_MORE_TEXT = "More: fetch_text url={url} start={start}"
