"""``PrivateModel``: wraps any ``Model`` so the provider never reads a contact detail, an account number, a name the
user lists or a street address.

Contact details and numbers get a fresh mask per request (the model can only name a placeholder it was given in
that request). A request with a ``PrivacyScope`` also hides the user's listed names and street addresses everywhere;
a chat's names keep the same placeholder across requests and restarts through the chat's stored map. The local name
model (when the user switched it on) never hides anything: the people it finds in the user's own text are only
suggested (``PrivacySources.suggest``), and the user picks Hide or Don't hide (names you choose, 2026-12-19). A
listed name's note goes to the model as one line naming its placeholder. Images go as they are: a look's screenshot
paints field boxes grey but can still show page text."""

from __future__ import annotations

import asyncio
import logging
import weakref
from dataclasses import dataclass, replace
from typing import AsyncIterator, Callable

from roost.llm.types import Model, ModelEvent, ModelRequest, PrivacyScope, TextDelta, ToolCallRequested
from roost.privacy.addresses import find_addresses
from roost.privacy.constants import NAME_KINDS, NOTES_LINE_LEAD, PLACEHOLDER_OPEN
from roost.privacy.detect import Finder, Found, find_private
from roost.privacy.mask import (
    Mask,
    build_mask,
    defuse,
    hide,
    merge_masks,
    only_keys,
    placeholders_of,
    reveal_args,
    value_key,
)
from roost.privacy.names import ListedName, find_listed, fold
from roost.privacy.own_text import cut_pages, own_part_finder, own_text_flags
from roost.privacy.sources import NameDetector, PrivacySources, installed
from roost.privacy.stream import DeltaRevealer
from roost.privacy.suggest_turns import TurnKey, claim, is_claimed, newest_own_text, turn_key

logger = logging.getLogger(__name__)

# One lock per chat, so two calls in one chat (a run and its helpers) never hand one number to two names.
_MAP_LOCKS: "weakref.WeakValueDictionary[tuple[str, str], asyncio.Lock]" = weakref.WeakValueDictionary()


@dataclass(frozen=True)
class _Plan:
    """``hiding``: what this request hides; ``revealing``: what the model's placeholders turn back into (the chat's
    whole map, so an old placeholder still reveals after its name left the list); ``extra``: the finders that
    hide addresses; ``strong``: the finder that hides listed names (it wins every overlap); ``finds``: the people
    the local model found in your newest own message, to suggest (None: the finder did not read it); ``notes``: each listed name's value key and its note."""

    hiding: Mask
    revealing: Mask
    extra: tuple[Finder, ...] = ()
    strong: tuple[Finder, ...] = ()
    finds: tuple[tuple[str, str], ...] | None = None
    notes: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class _Loaded:
    names: tuple[ListedName, ...] = ()
    start: Mask = Mask()
    detector: NameDetector | None = None
    map_loaded: bool = True   # False: the chat's map failed to load, so it must never be overwritten this call


def hide_request(request: ModelRequest, mask: Mask, extra: tuple[Finder, ...] = (),
                 strong: tuple[Finder, ...] = ()) -> ModelRequest:
    turns = tuple(replace(turn, text=hide(turn.text, mask, extra, strong)) for turn in request.turns)
    return replace(request, system=hide(request.system, mask, extra, strong), turns=turns)


def _needs_mask(request: ModelRequest, mask: Mask) -> bool:
    texts = (request.system, *(turn.text for turn in request.turns))
    return not mask.empty or any(PLACEHOLDER_OPEN in text for text in texts)


def _texts(request: ModelRequest) -> tuple[str, ...]:
    return (request.system, *(turn.text for turn in request.turns))


def _name_count(mask: Mask) -> int:
    return sum(1 for key, _ in mask.by_key if key.split(":", 1)[0] in NAME_KINDS)


def _warn(what: str, error: Exception) -> None:
    """Only the step and the error's type: a database error's message could quote a private value."""
    logger.warning("Privacy pass: couldn't %s (%s); going on without it", what, type(error).__name__)


async def _load(sources: PrivacySources | None, scope: PrivacyScope) -> _Loaded:
    """The list, the chat's map and the detector; a part that fails is left out (and logged)."""
    if sources is None:
        return _Loaded()
    names: tuple[ListedName, ...] = ()
    start, detector, map_loaded = Mask(), None, True
    try:
        names = tuple(await sources.names(scope.user_id))
    except Exception as error:
        _warn("load the private names", error)
    if scope.thread_id is not None:
        try:
            start = await sources.thread_map(scope.user_id, scope.thread_id)
        except Exception as error:
            map_loaded = False
            _warn("load the chat's placeholder map", error)
    try:
        detector = await sources.detector(scope.user_id)
    except Exception as error:
        _warn("load the name finder", error)
    return _Loaded(names, start, detector, map_loaded)


async def _save(sources: PrivacySources | None, scope: PrivacyScope, loaded: _Loaded, full: Mask) -> None:
    """Keep the chat's map when it grew; never when it failed to load (an empty start would replace the real one)."""
    if sources is None or scope.thread_id is None or not loaded.map_loaded:
        return
    if (_name_count(full) <= _name_count(loaded.start) and set(full.found) <= set(loaded.start.found)
            and set(full.own) <= set(loaded.start.own)):
        return
    try:
        await sources.save_map(scope.user_id, scope.thread_id, full)
    except Exception as error:
        _warn("save the chat's placeholder map", error)


def _overlaps(found: Found, firm: tuple[Found, ...]) -> bool:
    return any(found.start < other.end and other.start < found.end for other in firm)


def _model_finds(text: str | None, detector: NameDetector | None,
                 strong: Finder) -> tuple[tuple[str, str], ...] | None:
    """The people the local model finds in ``text`` (your newest own message, page spans cut), outside every listed
    name, each once; None when the finder did not read it (off, no text, or it failed, logged with no text). Only
    suggestions: they never enter the mask."""
    if detector is None or text is None:
        return None
    safe = defuse(text)
    try:
        found = tuple(own_part_finder(detector)(safe))
    except Exception as error:
        _warn("run the name finder", error)
        return None
    firm = tuple(strong(safe))
    people = ((item.kind, item.value) for item in found if item.kind == "person" and not _overlaps(item, firm))
    return tuple(dict.fromkeys(people))


def _note_keys(names: tuple[ListedName, ...]) -> tuple[tuple[str, str], ...]:
    """(value key, note) for each listed name with a note; the key is how the mask names its value."""
    return tuple((f"{entry.kind}:{fold(entry.name)}", entry.note) for entry in names if entry.note.strip())


def _addresses_in(text: str, strong: tuple[Finder, ...]) -> tuple[str, ...]:
    """The keys of the street addresses in ``text`` outside its page spans, cut as the mask cuts them (a listed
    name wins an overlap); the full pass runs only on a text that holds an address."""
    safe = cut_pages(defuse(text))
    if not find_addresses(safe):
        return ()
    return tuple(value_key(found) for found in find_private(safe, (find_addresses,), strong)
                 if found.kind == "address")


def _own_addresses(texts: tuple[str, ...], flags: tuple[bool, ...], keys: frozenset[str],
                   strong: tuple[Finder, ...]) -> tuple[str, ...]:
    """The keys of ``keys`` that are street addresses in the user's own texts (design §4: only those are private
    to a web search; one read only on a web page is hidden from the model all the same)."""
    own = (key for text, mine in zip(texts, flags) if mine for key in _addresses_in(text, strong))
    return tuple(key for key in dict.fromkeys(own) if key in keys)


def _scoped_plan(request: ModelRequest, loaded: _Loaded, suggest_at: int | None = None) -> _Plan:
    """``suggest_at``: the index of the one text the name finder reads for suggestions (None: none this call)."""
    names = loaded.names

    def listed(text: str) -> tuple[Found, ...]:
        return find_listed(text, names)
    strong: tuple[Finder, ...] = (listed,)
    extra: tuple[Finder, ...] = (find_addresses,)
    flags = own_text_flags(request)
    texts = _texts(request)
    fresh = build_mask(texts, extra=extra, strong=strong)
    notes = tuple(item for item in _note_keys(names) if item[0] in dict(fresh.by_key))
    if notes:   # a note may name another private value: it is numbered too, so the line never carries it
        fresh = build_mask((*texts, *(note for _, note in notes)), extra=extra, strong=strong)
    fresh_keys = frozenset(key for key, _ in fresh.by_key)
    own_now = _own_addresses(texts, flags, fresh_keys, strong)
    # The map keeps its old found keys (old placeholders still reveal; the web check still reads them); none is added.
    full = replace(merge_masks(loaded.start, fresh), found=loaded.start.found,
                   own=tuple(dict.fromkeys((*loaded.start.own, *own_now))))
    finds = _model_finds(texts[suggest_at] if suggest_at is not None else None, loaded.detector, listed)
    return _Plan(only_keys(full, fresh_keys), full, extra, strong, finds, notes)


@dataclass(frozen=True)
class _Prepared:
    """A request's plan and the request as the provider reads it (the same request when nothing needs hiding)."""

    plan: _Plan
    sent: ModelRequest


def _notes_line(sent: ModelRequest, plan: _Plan) -> str:
    """One line naming each noted listed name whose placeholder the hidden request holds; "" when none."""
    keys = dict(plan.hiding.by_key)
    texts = _texts(sent)
    parts = tuple(f"{keys[key]} is {hide(note, plan.hiding, plan.extra, plan.strong)}" for key, note in plan.notes
                  if key in keys and any(keys[key] in text for text in texts))
    return f"\n\n{NOTES_LINE_LEAD}{'; '.join(parts)}" if parts else ""


def _sent(request: ModelRequest, plan: _Plan) -> _Prepared:
    if not _needs_mask(request, plan.revealing):
        return _Prepared(plan, request)
    hidden = hide_request(request, plan.hiding, plan.extra, plan.strong)
    line = _notes_line(hidden, plan)
    return _Prepared(plan, replace(hidden, system=hidden.system + line) if line else hidden)


def _prepare_unscoped(request: ModelRequest) -> _Prepared:
    mask = build_mask(_texts(request))
    return _sent(request, _Plan(mask, mask))


def _prepare_scoped(request: ModelRequest, loaded: _Loaded, suggest_at: int | None = None) -> _Prepared:
    return _sent(request, _scoped_plan(request, loaded, suggest_at))


def _suggest_key(request: ModelRequest, scope: PrivacyScope) -> tuple[int, TurnKey] | None:
    """Your newest own message and its key, while it has not been suggested from yet; None otherwise."""
    index = newest_own_text(request)
    if index is None:
        return None
    key = turn_key(scope, _texts(request)[index])
    return None if is_claimed(key) else (index, key)


async def _suggest(sources: PrivacySources | None, scope: PrivacyScope, finds: tuple[tuple[str, str], ...]) -> bool:
    """Offer the model's finds as suggestions; best effort (a failure is logged by type and never stops the call).
    True when nothing failed."""
    suggest = getattr(sources, "suggest", None)
    if not finds or not callable(suggest):
        return True
    try:
        await suggest(scope.user_id, finds)
    except Exception as error:
        _warn("suggest the names the finder saw", error)
        return False
    return True


async def _offer(sources: PrivacySources | None, scope: PrivacyScope, plan: _Plan,
                 at: tuple[int, TurnKey] | None) -> None:
    """Suggest this message's finds; the message is kept as done only when the finder read it and nothing failed."""
    if at is None or plan.finds is None:
        return
    if await _suggest(sources, scope, plan.finds):
        claim(at[1])


def _map_lock(scope: PrivacyScope) -> asyncio.Lock | None:
    if scope.thread_id is None:
        return None
    key = (scope.user_id, scope.thread_id)
    lock = _MAP_LOCKS.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _MAP_LOCKS[key] = lock
    return lock


class PrivateModel:
    """A ``Model`` whose provider sees placeholders and whose caller sees real values."""

    def __init__(self, inner: Model, sources: Callable[[], PrivacySources | None] = installed) -> None:
        self.inner = inner
        self._sources = sources

    async def _prepare(self, request: ModelRequest) -> _Prepared:
        """The plan and the hidden request, built in a worker thread (listed names, addresses and the model all
        scan every text, on every call)."""
        scope = request.privacy
        if scope is None:
            return await asyncio.to_thread(_prepare_unscoped, request)
        sources = self._sources()
        lock = _map_lock(scope)
        at = _suggest_key(request, scope)
        index = at[0] if at is not None else None
        if lock is None:
            prepared = await asyncio.to_thread(_prepare_scoped, request, await _load(sources, scope), index)
            await _offer(sources, scope, prepared.plan, at)
            return prepared
        async with lock:   # load, number and save as one step for this chat
            loaded = await _load(sources, scope)
            prepared = await asyncio.to_thread(_prepare_scoped, request, loaded, index)
            await _save(sources, scope, loaded, prepared.plan.revealing)
        await _offer(sources, scope, prepared.plan, at)
        return prepared

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        prepared = await self._prepare(request)
        plan = prepared.plan
        if prepared.sent is request:
            async for event in self.inner.stream(request):
                yield event
            return
        given = placeholders_of(plan.hiding)   # look-alikes reveal only what this request gave the model
        revealer = DeltaRevealer(plan.revealing, given)
        try:
            async for event in self.inner.stream(prepared.sent):
                for shown in _revealed(event, revealer, plan.revealing, given):
                    yield shown
        except Exception:
            # Review round 1: a step that dies keeps what it had said (``steps._stream_step`` shows it).
            held = revealer.flush()
            if held:
                yield TextDelta(held)
            raise
        held = revealer.flush()
        if held:
            yield TextDelta(held)


def _revealed(event: ModelEvent, revealer: DeltaRevealer, mask: Mask,
              given: frozenset[str]) -> tuple[ModelEvent, ...]:
    """One provider event as the caller gets it: text through the revealer, held text before anything else, a
    tool call with real arguments."""
    if isinstance(event, TextDelta):
        shown = revealer.feed(event.text)
        return (TextDelta(shown),) if shown else ()
    held = revealer.flush()
    lead = (TextDelta(held),) if held else ()
    if isinstance(event, ToolCallRequested):
        return (*lead, replace(event, arguments=reveal_args(event.arguments, mask, given)))
    return (*lead, event)
