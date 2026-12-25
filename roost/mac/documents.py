"""``mac_read`` of a PDF, Word or Excel file (files to bots, Task 4): its bytes from the keeper, its text from
``roost.files.text.file_text``, and every refusal in the same plain sentences ``read_file_sent`` uses.

The kind comes from the name's extension and must be confirmed by the bytes (``sniff_kind``), so a renamed file
is never parsed as what its name claims. The text is outside content: it reaches the model as one escaped
``<untrusted_file>`` and the caller taints the run unless this bot wrote the file in a clean run."""

from __future__ import annotations

import html
import posixpath
from dataclasses import dataclass

from roost.constants import MAC_READ_DOC_KINDS
from roost.files.kinds import sniff_kind
from roost.files.text import FileUnreadable, file_text
from roost.files.texts import UNREADABLE_TEXT
from roost.files.tools import wrap_file_text
from roost.mac.models import FileBytes
from roost.mac.wrap import DATA_NOTE, clean_name


@dataclass(frozen=True)
class DocRead:
    text: str
    sha256: str | None = None   # set only when the file's text reached the model


def doc_kind(path: str) -> str | None:
    """``pdf``, ``docx`` or ``xlsx`` for a document's extension (any case), else ``None`` (a text file)."""
    return MAC_READ_DOC_KINDS.get(posixpath.splitext(path)[1].casefold())


def _unreadable(reason: str, name: str) -> str:
    return UNREADABLE_TEXT.get(reason, UNREADABLE_TEXT["broken"]).format(name=name)


async def document_text(label: str, path: str, file: FileBytes, expected: str, *, page: int = 1,
                        find: str | None = None) -> DocRead:
    """The document's text, wrapped, or one plain sentence when it can't be had."""
    name = clean_name(path.rstrip("/").rsplit("/", 1)[-1])
    if sniff_kind(name, file.data) != expected:
        return DocRead(_unreadable("broken", name))
    try:
        found = await file_text(file.data, expected, page=page, find=find)   # type: ignore[arg-type]
    except FileUnreadable as exc:
        return DocRead(_unreadable(exc.reason, name))
    header = f"File {html.escape(clean_name(path), quote=True)} in {html.escape(clean_name(label), quote=True)}."
    return DocRead(f"{header} {DATA_NOTE}\n{wrap_file_text(name, found)}", sha256=file.sha256)
