"""The Bot brain's pure listing rules: the word search and the page."""

from __future__ import annotations

from roost.brain.listing import matches, page_of, search_words
from roost.memory.models import Memory


def _memory(text: str, tags: tuple[str, ...] = ()) -> Memory:
    return Memory(id=text, user_id="u", bot_id=None, scope="*", kind="fact", text=text, source="user",
                  created_by_bot=None, importance=3, pinned=False, tainted=False, created_at="t", updated_at="t",
                  last_recalled_at=None, archived_at=None, tags=tags)


def test_search_words_fold_case_and_spaces():
    assert search_words("  Orchid   PRICES ") == ("orchid", "prices")
    assert search_words("") == ()
    assert search_words(None) == ()


def test_every_word_must_match_the_text_or_a_tag():
    memory = _memory("Checks orchid prices", tags=("bot:scout", "garden"))
    assert matches(memory, ("orchid",))
    assert matches(memory, ("garden", "prices"))
    assert not matches(memory, ("orchid", "tulip"))
    assert matches(memory, ())


def test_page_of_cuts_and_counts():
    rows = tuple(range(7))
    assert page_of(rows, limit=3, offset=0) == ((0, 1, 2), 7)
    assert page_of(rows, limit=3, offset=6) == ((6,), 7)
    assert page_of(rows, limit=3, offset=9) == ((), 7)
