"""The run's list of the files you sent (and the mail attachments kept), numbered for ``read_file_sent`` (like the pictures a run shows)."""

from __future__ import annotations

from roost.files.numbering import BOT, MAIL, OUTSIDE_SOURCES
from roost.files.origin import prompt_words
from roost.files.store import FileMeta
from roost.files.tools import quoted_name
from roost.files.texts import (
    BOT_FILE_LINE, BOT_FILES_PROMPT_LEAD, FILES_PROMPT_LEAD, FILES_PROMPT_NOTE, MADE_FILE_LINE, MADE_FILES_PROMPT_LEAD,
    MAIL_FILE_LINE, MAIL_FILES_PROMPT_LEAD,
)

_LABELS = {"pdf": "PDF", "text": "text", "markdown": "Markdown", "csv": "CSV", "docx": "Word", "xlsx": "Excel", "image": "picture", "other": "unknown type"}
_MB = 1024 * 1024


def size_text(n: int) -> str:
    """The size in 1024s, as the web and the phone show it."""
    return f"{n / _MB:.1f} MB" if n >= _MB else f"{max(1, round(n / 1024))} KB"


_size = size_text   # the older private name, which the tests read


def kind_label(kind: str) -> str:
    """A kind in plain words: PDF, Word, unknown type."""
    return _LABELS.get(kind, kind)


def _kind(f: FileMeta) -> str:
    return kind_label(f.kind)


def files_section(files: tuple[FileMeta, ...]) -> str | None:
    """The numbered list, or None when there is no file. Your files show their names; a kept mail attachment
    shows only its kind and size under its own lead, since its name came from outside and this prompt reaches runs
    that read no outside content (``read_file_sent`` shows the name, and taints)."""
    if not files:
        return None
    numbered = tuple(enumerate(files, 1))
    yours = [f"{n}. {quoted_name(f.name)} ({_kind(f)}, {size_text(f.size)})" for n, f in numbered if f.source not in OUTSIDE_SOURCES]
    fetched = [BOT_FILE_LINE.format(number=n, kind=_kind(f), size=size_text(f.size))
               for n, f in numbered if f.source == BOT and not f.origin]
    made = [MADE_FILE_LINE.format(number=n, what=prompt_words(f), kind=_kind(f), size=size_text(f.size))
            for n, f in numbered if f.origin]
    mail = [MAIL_FILE_LINE.format(number=n, kind=_kind(f), size=size_text(f.size))
            for n, f in numbered if f.source == MAIL]
    lines = [*([FILES_PROMPT_LEAD, *yours] if yours else []),
             *([BOT_FILES_PROMPT_LEAD, *fetched] if fetched else []),
             *([MADE_FILES_PROMPT_LEAD, *made] if made else []), *([MAIL_FILES_PROMPT_LEAD, *mail] if mail else [])]
    return "\n".join([*lines, FILES_PROMPT_NOTE])
