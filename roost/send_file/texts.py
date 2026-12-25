"""What send_file says: fixed words that never name the file."""

from __future__ import annotations

from roost.constants import SEND_FILE_MAX_BYTES, SEND_FILES_PER_RUN_MAX

_MB = 1024 * 1024

CAPTION = "Here's the file."
ACTIVITY = "sending a file to the chat"
SENT_TEXT = ("Sent the file to the user in this chat ({kind}, {size}). It's file {n} in your list: to attach it on a "
             "website, open the page's file box and call upload_file with file={n}.")
SENT_IN_CHAT_TEXT = "Sent the file to the user in this chat ({kind}, {size})."

BAD_ARGS_TEXT = ("Not sent: give one of the two, path (a file in your workspace, such as pdf/letter.pdf) or document "
                 "(a PDF on the Board, its title or id).")
NOT_PDF_TEXT = "Not sent: that document isn't a PDF yet. Make one with make_pdf_from_doc, then send that PDF."
EMPTY_TEXT = "Not sent: that file is empty."
CHANGED_TEXT = "Not sent: the file changed while I was reading it. Try again when nothing writes to it."
TOO_BIG_TEXT = (f"Not sent: that file is bigger than {SEND_FILE_MAX_BYTES // _MB} MB. Make it smaller (fewer or lighter "
                "pictures) or split it.")
UNREADABLE_TEXT = "Not sent: I couldn't read that file from the workspace."
UNAVAILABLE_TEXT = "Not sent: your workspace is unavailable right now."
NO_CHAT_TEXT = "Not sent: there's no chat to send the file to."
RUN_CAP_TEXT = (f"Not sent: that's {SEND_FILES_PER_RUN_MAX} files in this run already. Tell the user what you sent, "
                "and they can ask for more.")
