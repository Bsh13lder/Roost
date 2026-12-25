"""Find street addresses (Spanish and English) in a text, and tell a web address from them."""

from __future__ import annotations

import re

from roost.privacy.constants import (
    ADDRESS_NAME_WORDS_MAX,
    ADDRESS_SHORT_SUFFIXES,
    ADDRESS_STREET_SUFFIXES,
    ADDRESS_VIA_WORDS,
)
from roost.privacy.detect import Found

_CAP = r"[A-ZÁÉÍÓÚÑÜ][\wáéíóúñü'’]*"
_LOWER_LINK = r"(?:de|del|la|las|los|el|y)"
_VIA = "|".join(re.escape(word) for word in sorted(ADDRESS_VIA_WORDS, key=len, reverse=True))
_ES_NAME = rf"(?:{_LOWER_LINK}\s+)*{_CAP}(?:\s+(?:{_LOWER_LINK}\s+)*{_CAP}){{0,{ADDRESS_NAME_WORDS_MAX - 1}}}"
_ES = re.compile(
    rf"(?<!\w)(?i:{_VIA})\s*{_ES_NAME}\s+\d{{1,4}}[A-Za-z]?(?![\w])"
    rf"(?:,?\s*\d{{1,2}}\s?[ºª°]\s?[A-Za-z]?(?!\w))?"
    rf"(?:,?\s*\d{{5}}(?:\s+{_CAP})?)?")
_SUFFIX = "|".join(ADDRESS_STREET_SUFFIXES)
_EN_NAME = rf"{_CAP}(?:\s+{_CAP}){{0,{ADDRESS_NAME_WORDS_MAX - 2}}}"
_UK_POSTCODE = r"[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}"
_EN_TAIL = rf"(?:,\s*(?:{_CAP}\s+)?{_UK_POSTCODE}(?!\w))?"
_EN = re.compile(rf"(?<![\w])\d{{1,4}}[A-Za-z]?\s+{_EN_NAME}\s+(?i:{_SUFFIX})(?![\w])\.?{_EN_TAIL}")
_SHORT = "|".join(spelling for word in ADDRESS_SHORT_SUFFIXES for spelling in (word.capitalize(), word.upper()))
_EN_SHORT = re.compile(
    rf"(?<![\w])\d{{1,4}}[A-Za-z]?\s+{_EN_NAME}\s+(?:{_SHORT})(?![\w])\.?"
    rf"(?=\s*,|\s+{_UK_POSTCODE}(?!\w)){_EN_TAIL}")


def find_addresses(text: str) -> tuple[Found, ...]:
    """Every street address in ``text``, in order and never overlapping."""
    spans = sorted((m.start(), m.end()) for pattern in (_ES, _EN, _EN_SHORT) for m in pattern.finditer(text))
    kept: list[tuple[int, int]] = []
    for start, end in spans:
        if not kept or start >= kept[-1][1]:
            kept.append((start, end))
    return tuple(Found("address", start, end, text[start:end]) for start, end in kept)


# A web address: a scheme or "www.", or one word of host labels with a letters-only top-level label and an optional
# path ("web.whatsapp.com/", "booking.com/hotel"). Never a street address or a name, whatever a model says.
_WEB = re.compile(r"(?i)^(?:[a-z][a-z0-9+.-]*://\S+|www\.\S+|(?:[a-z0-9-]+\.)+[a-z]{2,24}(?:[/?#:]\S*)?)$")


def is_web_address(value: str) -> bool:
    """True when ``value`` is a web address (https://web.whatsapp.com, www.upwork.com, booking.com/hotel)."""
    return _WEB.match(value.strip()) is not None
