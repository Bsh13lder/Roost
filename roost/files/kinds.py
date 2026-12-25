"""What kind of file an upload is, read from its first bytes and (for plain text) its extension, never from a
claimed type."""

from __future__ import annotations

import io
import zipfile
from typing import Literal, get_args

from roost.media.process import is_picture

FileKind = Literal["pdf", "text", "markdown", "csv", "docx", "xlsx", "image", "other"]
FILE_KINDS: tuple[str, ...] = get_args(FileKind)
CANT_READ_TEXT = "Roost can't read this kind of file yet."

_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"
_TEXT_EXTENSIONS = {".txt": "text", ".md": "markdown", ".markdown": "markdown", ".csv": "csv"}
_MIMES = {
    "pdf": "application/pdf", "text": "text/plain; charset=utf-8", "markdown": "text/markdown; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _office_kind(data: bytes) -> FileKind | None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
    except (zipfile.BadZipFile, OSError):
        return None
    if any(n.startswith("word/") for n in names):
        return "docx"
    if any(n.startswith("xl/") for n in names):
        return "xlsx"
    return None


def _text_kind(name: str, data: bytes) -> FileKind | None:
    dot = name.rfind(".")
    kind = _TEXT_EXTENSIONS.get(name[dot:].lower()) if dot >= 0 else None
    if kind is None or b"\x00" in data:
        return None
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return kind  # type: ignore[return-value]


def sniff_kind(name: str, data: bytes, *, allow_other: bool = False) -> FileKind | None:
    """The file's kind, or ``None`` when Roost can't read it (``"other"`` instead, when ``allow_other``: a file a
    bot fetched is kept for you even if no bot can read it). Magic bytes win over the name."""
    kind = _known_kind(name, data)
    return "other" if kind is None and allow_other else kind


def _known_kind(name: str, data: bytes) -> FileKind | None:
    if data.startswith(_PDF_MAGIC):
        return "pdf"
    if data.startswith(_ZIP_MAGIC):
        return _office_kind(data)
    if is_picture(data):
        return "image"
    return _text_kind(name, data)


def mime_for(kind: str, data: bytes) -> str:
    if kind != "image":
        return _MIMES.get(kind, "application/octet-stream")
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"
