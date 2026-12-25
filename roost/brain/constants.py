"""The Bot brain hub's limits (its own module so the shared constants stay untouched)."""

from __future__ import annotations

BRAIN_PAGE_DEFAULT = 100        # memories on one page of the hub
BRAIN_PAGE_MAX = 500            # the most one request may ask for
BRAIN_SCAN_MAX = 2000           # the most memories read (and decrypted) for one listing
BRAIN_QUERY_MAX_CHARS = 200     # the search box's longest text
BRAIN_DECISIONS_MAX = 500       # decisions listed across every bot
