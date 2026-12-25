"""Private names, task 7: a web search or a page that carries a hidden private value asks first.

The privacy pass hides private names from the model and puts the real ones back into tool arguments, so the gate
sees ``web_search("María López lawyer")`` with the real name in it. ``HiddenSource`` gives a run's private entries:
every name you list now, with its other spellings as one entry (a listed name the chat never mentioned is still
private), then the chat map's street addresses found in your own text (a name the old guessing finder found is not
hidden now, so it is not private here either; one you chose to hide is a listed name). An
address read only on a web page is hidden from the model but is not private here (design §4: a public name that came
from a web page never asks). ``carried_entries`` finds which entries an exit call carries, with any spelling, folded
and on word edges, in every string argument and in a URL's decoded form (a path or a query string counts).
``exit_verdict`` is the gate's rule after ``judge`` said ``do``: your own chat runs it when your own words name every
carried entry (any spelling), else the card, which names each entry once by its listed spelling; a routine or a
chain goes to the routine reviewer, which allows it only when its consenting words name every carried entry
(else a plain refusal, never a skip card);
anything else is never. A public name (one not in the map or the list) is never checked."""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable, Iterable, Iterator
from dataclasses import replace
from typing import Any, Mapping
from urllib.parse import unquote_plus

from roost.approvals.models import PendingCall
from roost.approvals.preview import hidden_exit_title
from roost.approvals.rows import with_rows
from roost.approvals.texts import NEEDS_YOUR_OK_TEXT
from roost.privacy.constants import HIDDEN_EXIT_TEXT
from roost.privacy.mask import Mask
from roost.privacy.names import ListedName, fold
from roost.privacy.sources import PrivacySources
from roost.routine_review.rules import routine_reviewer_on
from roost.talk.new_site import askable_url, page_step
from roost.talk.run_kinds import chain_run, routine_run
from roost.talk.verdict import GateContext, Verdict

logger = logging.getLogger(__name__)

Spellings = tuple[str, ...]   # one private value: its listed (or first seen) spelling first, then its others
HiddenSource = Callable[[], Awaitable[tuple[Spellings, ...]]]
WordsSource = Callable[[], Awaitable[tuple[str, ...]]]

_SEPARATORS = re.compile(r"[\W_]+")


def _plain(text: str) -> str:
    """Folded, with every run of non-letters and non-digits one space, padded so a match is on word edges."""
    return f" {' '.join(_SEPARATORS.sub(' ', fold(text)).split())} "


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
        decoded = unquote_plus(value)
        if decoded != value:
            yield decoded
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def as_entries(values: Iterable[str | Spellings]) -> tuple[Spellings, ...]:
    """Each value as an entry: a bare string is an entry of one spelling."""
    return tuple((value,) if isinstance(value, str) else tuple(value) for value in values)


def _names_entry(haystacks: tuple[str, ...], entry: Spellings) -> bool:
    """Any of the entry's spellings is in the haystacks, folded and on word edges."""
    needles = (_plain(spelling) for spelling in entry)
    return any(needle.strip() != "" and any(needle in haystack for haystack in haystacks) for needle in needles)


def carried_entries(arguments: Mapping[str, Any], entries: Iterable[str | Spellings]) -> tuple[Spellings, ...]:
    """The private entries ``arguments`` carry (any spelling), in ``entries`` order, each once."""
    known = as_entries(entries)
    if not known:
        return ()
    haystacks = tuple(_plain(text) for text in _strings(arguments))
    return tuple(dict.fromkeys(entry for entry in known if _names_entry(haystacks, entry)))


def hidden_in(arguments: Mapping[str, Any], entries: Iterable[str | Spellings]) -> tuple[str, ...]:
    """The private values ``arguments`` carry, each named once by its first (listed) spelling."""
    return tuple(entry[0] for entry in carried_entries(arguments, entries))


def named_in_words(carried: Iterable[str | Spellings], words: tuple[str, ...]) -> bool:
    """True when the words name every carried entry, with any of its spellings (folded, on word edges)."""
    entries = as_entries(carried)
    haystacks = tuple(_plain(text) for text in words)
    return bool(entries) and all(_names_entry(haystacks, entry) for entry in entries)


def _private_entries(mask: Mask, listed: tuple[ListedName, ...]) -> tuple[Spellings, ...]:
    """Every name you list (with its other spellings), then the chat's addresses found in your own text, each once;
    an address that is a listed spelling joins that entry. The map's old ``found`` names are not private."""
    entries = tuple((entry.name, *entry.variants) for entry in listed)
    spelled = {_plain(spelling) for entry in entries for spelling in entry}
    values = (mask.value_of(key) for key in dict.fromkeys(mask.own))
    kept = tuple(dict.fromkeys(value for value in values if value and _plain(value) not in spelled))
    return (*entries, *((value,) for value in kept))


def hidden_source(sources: PrivacySources | None, user_id: str, thread_id: str | None) -> HiddenSource | None:
    """A run's private entries, read only when an exit call asks; ``None`` with no sources or no chat."""
    if sources is None or not thread_id:
        return None
    chat = thread_id

    async def read() -> tuple[Spellings, ...]:
        try:
            mask = await sources.thread_map(user_id, chat)
            listed = await sources.names(user_id)
        except Exception as exc:
            logger.warning("Could not read the private names for a web check: %s", type(exc).__name__)
            return ()
        return _private_entries(mask, tuple(listed))
    return read


def exit_step(name: str, arguments: Mapping[str, Any], carried: Iterable[str | Spellings]) -> PendingCall | None:
    """The card's step for an exit call that carries private entries (each named once, by its listed spelling):
    ``open_page`` is an Open card on its canonical address (its Yes opens exactly that), the others the call as
    made. ``None`` when the card can't show it."""
    title = hidden_exit_title(name, tuple(entry[0] for entry in as_entries(carried)))
    url = askable_url(arguments.get("url")) if name == "open_page" else None
    if url is not None:
        return replace(page_step(url), title=title, private_exit=True)
    return with_rows(PendingCall(tool=name, arguments=dict(arguments), topic=None, title=title, private_exit=True))


async def _your_words(owner: WordsSource | None) -> tuple[str, ...]:
    if owner is None:
        return ()
    try:
        return await owner()
    except Exception as exc:
        logger.warning("Could not read your own messages for a web check: %s", type(exc).__name__)
        return ()


async def exit_verdict(verdict: Verdict, carried: tuple[Spellings, ...], ctx: GateContext,
                       owner: WordsSource | None) -> Verdict:
    """What an exit call that carries ``carried`` does, given ``judge`` said ``verdict`` (a ``do``). A routine or
    chain run hands the entries to the routine reviewer, which checks its consenting words for them."""
    if ctx.owner_chat:
        if named_in_words(carried, await _your_words(owner)):
            return verdict
        if ctx.approval is None or not ctx.approval.cards:
            return Verdict("never", "needs_your_ok", NEEDS_YOUR_OK_TEXT)
        return Verdict("ask", "hidden_exit")
    if routine_reviewer_on() and (routine_run(ctx) or chain_run(ctx)):
        return replace(verdict, reason="routine_review", carried=carried)
    return Verdict("never", "hidden_exit", HIDDEN_EXIT_TEXT)
