"""A fetched page's main text (fetch_text): what kind of bytes came back, and the article without its chrome.

jusText (BSD-2-Clause) classifies each paragraph as content or boilerplate by its length, link density and
stop-word share (English and Spanish stop lists together, the user's languages). Scripts, styles and comments are
gone before that. A short page whose every paragraph looks like boilerplate (an opening-hours page) falls back to
all of its paragraphs: better a menu than nothing. Pure functions over bytes; the caller runs them in a thread."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import justext
from lxml import etree
from lxml import html as lxml_html

from roost.constants import FETCH_TEXT_LINKS_MAX, FETCH_TEXT_MAX_CHARS, FETCH_TEXT_MIN_CHARS, FETCH_TEXT_SNIFF_BYTES, FETCH_TEXT_TITLE_MAX
from roost.documents.pdf_ops import is_pdf

Kind = Literal["html", "pdf", "other"]

_BOM = b"\xef\xbb\xbf"
_HTML_STARTS = (b"<!doctype html", b"<html")
_HTML_TAGS = (b"<html", b"<head", b"<body")
_STOPLIST = frozenset(justext.get_stoplist("English")) | frozenset(justext.get_stoplist("Spanish"))
_PARSE_ERRORS = (etree.LxmlError, ValueError, UnicodeDecodeError, TypeError)
_WEB_SCHEMES = ("http://", "https://")


@dataclass(frozen=True)
class Extracted:
    title: str
    text: str
    links: tuple[str, ...]   # the page's absolute web links, for the run's link scope


class ExtractFailed(Exception):
    """The bytes could not be read as a page."""


def sniff(data: bytes) -> Kind:
    """What the bytes are: a PDF, HTML (a doctype or a tag near the start), or something else."""
    if is_pdf(data):
        return "pdf"
    head = data[:FETCH_TEXT_SNIFF_BYTES].removeprefix(_BOM).lstrip().lower()
    if head.startswith(_HTML_STARTS) or any(tag in head for tag in _HTML_TAGS):
        return "html"
    return "other"


def _lines(paragraphs: list) -> list[str]:
    return [" ".join(p.text.split()) for p in paragraphs if p.text and p.text.strip()]


def _title_and_links(data: bytes) -> tuple[str, tuple[str, ...]]:
    try:
        doc = lxml_html.document_fromstring(data)
    except _PARSE_ERRORS:
        return "", ()
    title = " ".join((doc.findtext(".//title") or "").split())[:FETCH_TEXT_TITLE_MAX]
    links: list[str] = []
    for href in doc.xpath("//a/@href"):
        link = str(href).strip()
        if link.startswith(_WEB_SCHEMES) and link not in links:
            links.append(link)
        if len(links) >= FETCH_TEXT_LINKS_MAX:
            break
    return title, tuple(links)


def extract_text(data: bytes) -> Extracted:
    """The page's title, main text (its paragraphs one per line) and links. ``ExtractFailed`` when jusText can't
    read the bytes as HTML at all."""
    try:
        paragraphs = justext.justext(data, _STOPLIST)
    except _PARSE_ERRORS as exc:
        raise ExtractFailed(str(exc)) from exc
    lines = _lines([p for p in paragraphs if not p.is_boilerplate])
    if len("\n".join(lines)) < FETCH_TEXT_MIN_CHARS:
        lines = _lines(list(paragraphs))
    title, links = _title_and_links(data)
    return Extracted(title=title, text="\n".join(lines)[:FETCH_TEXT_MAX_CHARS], links=links)
