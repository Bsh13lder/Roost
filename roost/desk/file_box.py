"""Putting one of the owner's chat pictures (``upload_picture``, owner 2026-12-05) or one of the chat's files
(``upload_file``, 2026-12-19) into a page's file box.

Roost, never the model, gives the one ``<input type=file>`` the card named a single JPEG: in the isolated world
``roost-box`` (``box_text.py``) a ``DataTransfer`` holding the file is set as the box's ``files`` and the page gets
the same ``input`` and ``change`` events a person's pick fires. No file picker opens and nothing is written on the
computer's disk. A box that is not a file input, is switched off (``BOX_OFF``), or whose ``accept`` list leaves out the file gets
nothing: a JPEG picture's refusal is ``NOT_IMAGES``, any other file's is ``not_kind:<the box's list>``. A box takes
a file when its ``accept`` is empty or ``*/*``, or one entry matches the file's own mime (``type/*`` or exact) or its
name's extension (``box_takes``, mirrored in the page script). The bytes go to the browser only, never to a log."""

from __future__ import annotations

import base64
import re
from typing import Final

from roost.constants import CU_UPLOAD_ACCEPT_MAX_CHARS
from roost.desk.box_text import call_on_node
from roost.desk.page_geometry import CdpSender

PUT: Final = "put"
NOT_FILE_BOX: Final = "not_file_box"
NOT_IMAGES: Final = "not_images"
BOX_OFF: Final = "box_off"
REFUSED: Final = "refused"
NOT_KIND_PREFIX: Final = "not_kind:"     # + the box's accept list, cleaned: any file but a JPEG picture
_WORDS: Final = frozenset({PUT, NOT_FILE_BOX, NOT_IMAGES, BOX_OFF, REFUSED})
_JPEG: Final = "image/jpeg"
_ACCEPT_KEPT = re.compile(r"[^a-z0-9./*+,\- ]")

# Page-side, run on the element itself.
_PUT_FILE = """function (name, mime, b64) {
  if (this.tagName !== "INPUT" || String(this.type).toLowerCase() !== "file") return "not_file_box";
  if (this.disabled) return "box_off";
  const raw = String(this.accept || "").toLowerCase();
  const accept = raw.split(",").map((a) => a.trim()).filter(Boolean);
  const base = String(mime).split(";")[0].trim().toLowerCase();
  const dot = String(name).lastIndexOf(".");
  const ext = dot >= 0 ? String(name).slice(dot).toLowerCase() : "";
  const sameMime = (m) => (m === "image/jpg" ? "image/jpeg" : m);
  const sameExt = (e) => (e === ".jpeg" ? ".jpg" : e);
  const takes = (a) => a === "*/*" || (a.endsWith("/*") && base.startsWith(a.slice(0, -1)))
    || sameMime(a) === sameMime(base) || (a.startsWith(".") && ext !== "" && sameExt(a) === sameExt(ext));
  if (accept.length && !accept.includes("*/*") && !accept.some(takes)) {
    return base === "image/jpeg" ? "not_images" : "not_kind:" + raw;
  }
  const text = atob(b64);
  const bytes = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i += 1) bytes[i] = text.charCodeAt(i);
  const box = new DataTransfer();
  box.items.add(new File([bytes], name, { type: base }));
  this.files = box.files;
  if (!this.files || this.files.length !== 1) return "refused";
  // Checked before the events: many pages (Upwork among them) read the pick on change and then empty the box so
  // the same file can be picked again (owner, 2026-12-06: four good uploads were reported as refused).
  this.dispatchEvent(new Event("input", { bubbles: true }));
  this.dispatchEvent(new Event("change", { bubbles: true }));
  return "put";
}"""



def _base(mime: str) -> str:
    return mime.split(";")[0].strip().lower()


def _same_mime(mime: str) -> str:
    return _JPEG if mime == "image/jpg" else mime


def _same_ext(ext: str) -> str:
    return ".jpg" if ext == ".jpeg" else ext


def _entry_takes(entry: str, ext: str, base: str) -> bool:
    if entry == "*/*" or _same_mime(entry) == _same_mime(base):
        return True
    if entry.endswith("/*"):
        return base.startswith(entry[:-1])
    return entry.startswith(".") and bool(ext) and _same_ext(entry) == _same_ext(ext)


def box_takes(accept: str, name: str, mime: str) -> bool:
    """Whether a box whose ``accept`` is this takes a file of this name and mime (the page script's own rule)."""
    entries = [a.strip() for a in accept.lower().split(",") if a.strip()]
    dot = name.rfind(".")
    ext = name[dot:].lower() if dot >= 0 else ""
    return not entries or any(_entry_takes(entry, ext, _base(mime)) for entry in entries)


def clean_accept(raw: str) -> str:
    """The box's ``accept`` list as Roost shows it: page text, so only the characters a list of types uses, one
    space after each comma, within ``CU_UPLOAD_ACCEPT_MAX_CHARS``."""
    kept = _ACCEPT_KEPT.sub("", raw.lower())
    entries = [a.strip() for a in kept.split(",") if a.strip()]
    return ", ".join(entries)[:CU_UPLOAD_ACCEPT_MAX_CHARS].strip(" ,")


def refusal_word(accept: str, mime: str) -> str:
    """Why a box that doesn't take the file says no: a JPEG picture keeps ``NOT_IMAGES``; any other file
    ``not_kind:<the box's list>``."""
    return NOT_IMAGES if _base(mime) == _JPEG else NOT_KIND_PREFIX + clean_accept(accept)


def refused_kind(word: str) -> str | None:
    """The box's list from a ``not_kind`` word; ``None`` for any other word."""
    return word[len(NOT_KIND_PREFIX):] if word.startswith(NOT_KIND_PREFIX) else None


async def put_file(client: CdpSender, session_id: str, backend_id: int, name: str, mime: str, data: bytes) -> str:
    """``PUT``, or why not: ``NOT_FILE_BOX``, ``NOT_IMAGES``, ``not_kind:<list>``, ``BOX_OFF`` (disabled) or
    ``REFUSED`` (gone, another frame, or it threw)."""
    encoded = base64.b64encode(data).decode("ascii")
    word = await call_on_node(client, session_id, backend_id, _PUT_FILE,
                              [{"value": name}, {"value": mime}, {"value": encoded}])
    if isinstance(word, str) and word.startswith(NOT_KIND_PREFIX):
        return refusal_word(word[len(NOT_KIND_PREFIX):], mime)
    return word if word in _WORDS else REFUSED
