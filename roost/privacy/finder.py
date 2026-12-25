"""The local name model as the privacy pass sees it (private names, Task 5): a ``NameDetector`` finds people's names
and street addresses in the user's own text. ``FakeDetector`` stands in for it in tests and the scripted gateway;
``load_detector`` opens the real one (``gliner_onnx.py``) from checked files, behind ``CommonWordGuard`` (a name
that is also an everyday word counts only when capitalised mid-sentence) and ``CachedDetector`` (each text is
scored once, keyed by a keyed hash so the cache never holds the text)."""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Protocol

from roost.privacy.constants import (
    COMMON_WORD_NAMES,
    NAME_FINDER_CACHE_ENTRIES,
    NAME_FINDER_CHUNK_WORDS,
    NAME_FINDER_LABELS,
    NAME_FINDER_MAX_TOKENS,
    NAME_FINDER_MAX_WIDTH,
    NAME_FINDER_THRESHOLD,
    SENTENCE_ENDS,
)
from roost.privacy.addresses import is_web_address
from roost.privacy.detect import Found
from roost.privacy.gliner_onnx import GlinerOnnx, GlinerSettings
from roost.privacy.model_files import files_verified
from roost.privacy.names import fold

logger = logging.getLogger(__name__)


class NameDetector(Protocol):
    """A local model that finds people's names and street addresses (kinds ``person`` and ``address``). Sync, CPU."""

    def find(self, text: str) -> tuple[Found, ...]: ...


class FakeDetector:
    """Finds exactly the given values (value → kind) wherever they appear, in order."""

    def __init__(self, names: dict[str, str]) -> None:
        self._names = tuple(names.items())

    def find(self, text: str) -> tuple[Found, ...]:
        found: list[Found] = []
        for value, kind in self._names:
            at = text.find(value)
            while at >= 0:
                found.append(Found(kind, at, at + len(value), value))
                at = text.find(value, at + len(value))
        return tuple(sorted(found, key=lambda item: item.start))


def _starts_sentence(text: str, start: int) -> bool:
    before = text[:start].rstrip(" \t\"'«“(")
    return not before or before[-1] in SENTENCE_ENDS


def _is_word(text: str, found: Found) -> bool:
    if found.kind != "person" or fold(found.value) not in COMMON_WORD_NAMES:
        return False
    return not found.value[:1].isupper() or _starts_sentence(text, found.start)


class CommonWordGuard:
    """Drops a found person that is an everyday word ("rosa", "luz") written in lower case or starting a sentence,
    and any find that is a web address (the model once took https://web.whatsapp.com for a street address)."""

    def __init__(self, inner: NameDetector) -> None:
        self._inner = inner

    def find(self, text: str) -> tuple[Found, ...]:
        return tuple(found for found in self._inner.find(text)
                     if not _is_word(text, found) and not is_web_address(found.value))


_PARAGRAPH = re.compile(r"\S(?:.*?\S)?(?=\s*\n\s*\n|\s*\Z)", re.S)


def paragraphs(text: str) -> tuple[tuple[int, str], ...]:
    """Each blank-line-separated part of ``text`` with where it starts."""
    return tuple((match.start(), match.group()) for match in _PARAGRAPH.finditer(text))


def _shifted(found: tuple[Found, ...], offset: int) -> tuple[Found, ...]:
    return tuple(Found(item.kind, item.start + offset, item.end + offset, item.value) for item in found)


class CachedDetector:
    """Runs ``inner`` once per paragraph (so a long prompt with one changed part costs one part); the newest
    ``entries`` results are kept, keyed by an HMAC of the paragraph. Safe to call from several threads."""

    def __init__(self, inner: NameDetector, key: bytes, entries: int = NAME_FINDER_CACHE_ENTRIES) -> None:
        self._inner = inner
        self._key = key
        self._entries = entries
        self._cache: OrderedDict[bytes, tuple[Found, ...]] = OrderedDict()
        self._lock = threading.Lock()

    def find(self, text: str) -> tuple[Found, ...]:
        found: tuple[Found, ...] = ()
        for offset, part in paragraphs(text):
            found = (*found, *_shifted(self._find_part(part), offset))
        return found

    def _find_part(self, part: str) -> tuple[Found, ...]:
        digest = hmac.new(self._key, part.encode("utf-8"), hashlib.sha256).digest()
        with self._lock:
            if digest in self._cache:
                self._cache.move_to_end(digest)
                return self._cache[digest]
        found = _score_with(self._inner, part)
        if found is None:   # the model failed: nothing found this time, and the part is scored again next time
            return ()
        with self._lock:
            self._cache[digest] = found
            while len(self._cache) > self._entries:
                self._cache.popitem(last=False)
        return found


def _score_with(inner: NameDetector, part: str) -> tuple[Found, ...] | None:
    """The part's finds, or None when the model raised (one bad paragraph costs only its own finds; only the
    error's type is logged)."""
    try:
        return tuple(inner.find(part))
    except Exception as error:
        logger.warning("Privacy pass: the name model failed on one part of a text (%s)", type(error).__name__)
        return None


def settings() -> GlinerSettings:
    return GlinerSettings(NAME_FINDER_LABELS, NAME_FINDER_THRESHOLD, NAME_FINDER_MAX_WIDTH, NAME_FINDER_CHUNK_WORDS,
                          NAME_FINDER_MAX_TOKENS)


def load_detector(models_dir: Path) -> NameDetector | None:
    """The real detector from ``models_dir``, or None when its files are missing, altered or will not open."""
    if not files_verified(models_dir):
        return None
    try:
        model = GlinerOnnx(models_dir / "model.onnx", models_dir / "tokenizer.json", settings())
    except Exception as error:   # a broken file or runtime: the pass goes on without the model
        logger.warning("Privacy pass: couldn't open the name model (%s)", type(error).__name__)
        return None
    return CachedDetector(CommonWordGuard(model), secrets.token_bytes(32))
