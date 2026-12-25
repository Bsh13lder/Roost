"""Text from a sent file, whatever its kind, for ``read_file_sent`` and ``mac_read``.

A file is a stranger's: it is parsed in a worker thread under ``FILE_PARSE_TIMEOUT_S`` and any failure becomes a
``FileUnreadable`` with a plain ``reason`` (``locked``, ``scan``, ``broken``, ``too_slow``) that callers turn into
one sentence. Callers never pass an image (a picture goes to the model as a picture): that is a ``ValueError``."""

from __future__ import annotations

import asyncio
import io
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from roost.computer_use.pdf_text import PAGE_MARK
from roost.constants import (
    FILE_FIND_CONTEXT_LINES,
    FILE_FIND_HITS_MAX,
    FILE_PARSE_TIMEOUT_S,
    FILE_PARSE_WORKERS,
    FILE_PDF_PAGES_PER_CALL,
    FILE_TEXT_MAX_CHARS,
)
from roost.files.kinds import FileKind

logger = logging.getLogger(__name__)
_POOL = ThreadPoolExecutor(FILE_PARSE_WORKERS, thread_name_prefix="file-parse")


@dataclass(frozen=True)
class FileText:
    text: str
    page: int
    pages: int | None
    more: bool
    next_page: int | None = None   # a PDF: the page to read next so none is skipped (None: nothing to read on to)


class FileUnreadable(Exception):
    """The file's text can't be had; ``reason`` is ``locked``, ``scan``, ``broken`` or ``too_slow``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _is_password_error(exc: BaseException) -> bool:
    chain = [exc, exc.__cause__, exc.__context__, *(getattr(exc, "args", ()) or ())]
    return any("password" in f"{type(e).__name__} {e}".lower() for e in chain if isinstance(e, BaseException))


def _check(deadline: float) -> None:
    """Stops a worker that has outlived its time: it raises from inside, so no thread keeps running."""
    if time.monotonic() > deadline:
        raise FileUnreadable("too_slow")


def _hits(text: str, find: str | None) -> int:
    low = (find or "").lower()
    return sum(low in line.lower() for line in text.splitlines()) if low else 0


def _page_text(page) -> str:
    return page.extract_text() or ""


def _pdf_pages(pages: list, start: int, end: int, deadline: float, find: str | None) -> list[str]:
    parts: list[str] = []
    hits = 0
    for n in range(start, end):
        _check(deadline)
        body = _page_text(pages[n])
        parts += [PAGE_MARK.format(n=n + 1), body]
        hits += _hits(body, find)
        if find and hits > FILE_FIND_HITS_MAX:
            break
    return parts


def _pdf_parse(data: bytes, page: int, deadline: float, find: str | None) -> tuple[str, int, bool]:
    import pdfplumber

    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = list(pdf.pages)
            total = len(pages)
            start = max(page, 1) - 1
            end = total if find else min(total, start + FILE_PDF_PAGES_PER_CALL)
            parts = _pdf_pages(pages, start, end, deadline, find)
    except FileUnreadable:
        raise
    except Exception as exc:  # noqa: BLE001 - a stranger's file
        if _is_password_error(exc):
            raise FileUnreadable("locked") from exc
        raise FileUnreadable("broken") from exc
    if start < total and not any(p.strip() for p in parts[1::2]):
        raise FileUnreadable("scan")
    return "\n".join(parts), total, end < total


class _Lines:
    """Lines gathered up to a size cap (none while searching: the deadline and the hit stop rule then)."""

    def __init__(self, deadline: float, capped: bool) -> None:
        self.lines: list[str] = []
        self.size = 0
        self.full = False
        self._deadline, self._capped = deadline, capped

    def add(self, line: str) -> bool:
        _check(self._deadline)
        self.lines.append(line)
        self.size += len(line) + 1
        if self._capped and self.size > FILE_TEXT_MAX_CHARS:
            self.full = True
        return not self.full


def _docx_parse(data: bytes, deadline: float, capped: bool) -> tuple[str, bool]:
    from docx import Document

    doc = Document(io.BytesIO(data))
    out = _Lines(deadline, capped)
    for p in doc.paragraphs:
        if not out.add(p.text):
            return "\n".join(out.lines), True
    for table in doc.tables:
        for row in table.rows:
            if not out.add("\t".join(cell.text for cell in row.cells)):
                return "\n".join(out.lines), True
    return "\n".join(out.lines), False


def _sheet_rows(sheet):
    return sheet.iter_rows(values_only=True)


def _xlsx_parse(data: bytes, deadline: float, capped: bool) -> tuple[str, bool]:
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out = _Lines(deadline, capped)
    try:
        for sheet in book.worksheets:
            out.add(f"## {sheet.title}")
            for row in _sheet_rows(sheet):
                if not out.add("\t".join("" if v is None else str(v) for v in row)):
                    return "\n".join(out.lines), True
        return "\n".join(out.lines), False
    finally:
        book.close()


def _parse(data: bytes, kind: str, page: int, deadline: float, find: str | None) -> tuple[str, int | None, bool]:
    """(text, pages, more) for one kind; runs in the parser pool and stops itself at ``deadline``."""
    if kind == "pdf":
        return _pdf_parse(data, page, deadline, find)
    try:
        if kind == "docx":
            return _office(_docx_parse, data, deadline, find)
        if kind == "xlsx":
            return _office(_xlsx_parse, data, deadline, find)
    except FileUnreadable:
        raise
    except Exception as exc:  # noqa: BLE001 - a stranger's file
        raise FileUnreadable("broken") from exc
    return data.decode("utf-8", errors="replace"), None, False


def _office(parser, data: bytes, deadline: float, find: str | None) -> tuple[str, None, bool]:
    text, more = parser(data, deadline, not find)
    return text, None, more


def _find(text: str, needle: str) -> tuple[str, bool]:
    lines = text.splitlines()
    low = needle.lower()
    hits = [i for i, line in enumerate(lines) if low in line.lower()]
    more = len(hits) > FILE_FIND_HITS_MAX
    keep: set[int] = set()
    for i in hits[:FILE_FIND_HITS_MAX]:
        keep.update(range(max(0, i - FILE_FIND_CONTEXT_LINES), min(len(lines), i + FILE_FIND_CONTEXT_LINES + 1)))
    out: list[str] = []
    last = -2
    for i in sorted(keep):
        if i != last + 1 and out:
            out.append("--")
        out.append(lines[i])
        last = i
    return "\n".join(out), more


async def file_text(data: bytes, kind: FileKind, *, page: int = 1, find: str | None = None) -> FileText:
    """The text of ``data``; a PDF is read ``FILE_PDF_PAGES_PER_CALL`` pages from ``page``."""
    if kind == "image":
        raise ValueError("a picture has no text; send it to the model as a picture")
    try:
        deadline = time.monotonic() + FILE_PARSE_TIMEOUT_S
        job = asyncio.get_running_loop().run_in_executor(_POOL, _parse, data, kind, page, deadline, find)
        text, pages, more = await asyncio.wait_for(job, FILE_PARSE_TIMEOUT_S)
    except asyncio.TimeoutError as exc:
        raise FileUnreadable("too_slow") from exc
    except FileUnreadable:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("A file could not be read: %s", type(exc).__name__)
        raise FileUnreadable("broken") from exc
    if find:
        text, more = _find(text, find)
    first = max(page, 1)
    next_page = first + FILE_PDF_PAGES_PER_CALL if kind == "pdf" and more and not find else None
    if len(text) > FILE_TEXT_MAX_CHARS:
        text, more = text[:FILE_TEXT_MAX_CHARS], True
        if kind == "pdf" and not find:   # the page cut in half is read again: the next read starts there
            whole = len(re.findall(r"^--- page \d+ ---$", text, re.M)) - 1
            next_page = first + whole if whole >= 1 else None
    return FileText(text=text, page=first, pages=pages, more=more, next_page=next_page)
