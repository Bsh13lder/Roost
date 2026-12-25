"""Where the privacy pass reads a user's private names from: the listed names, each chat's placeholder map and the
local name model, and where the model's finds go as suggestions. One process-wide holder, set by the gateway's ``create_app`` at startup and cleared at shutdown;
tests install their own. With nothing installed, the pass hides only what it always did (and street addresses when
the request carries a scope)."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Awaitable, Callable, Generic, Iterable, Protocol, TypeVar

from roost.privacy import finder
from roost.privacy.constants import NAME_FINDER_FAKE, NAME_FINDER_FAKE_NAMES, PRIVACY_SOURCES_CACHE_S
from roost.privacy.finder import NameDetector
from roost.privacy.mask import Mask
from roost.privacy.model_files import files_signature
from roost.privacy.names import ListedName

__all__ = ("NameDetector", "PrivacySources", "StorePrivacySources", "forget_kept", "install", "installed")

_T = TypeVar("_T")


def _monotonic() -> float:
    return time.monotonic()


class PrivacySources(Protocol):
    async def names(self, user_id: str) -> tuple[ListedName, ...]: ...

    async def thread_map(self, user_id: str, thread_id: str) -> Mask: ...

    async def save_map(self, user_id: str, thread_id: str, mask: Mask) -> None: ...

    async def detector(self, user_id: str) -> NameDetector | None: ...

    async def suggest(self, user_id: str, finds: Iterable[tuple[str, str]]) -> None: ...


class _Suggester(Protocol):
    async def suggest(self, user_id: str, finds: Iterable[tuple[str, str]]) -> None: ...


class _NameStore(Protocol):
    async def list(self, user_id: str) -> tuple[ListedName, ...]: ...

    async def thread_map(self, user_id: str, thread_id: str) -> Mask: ...

    async def save_map(self, user_id: str, thread_id: str, mask: Mask) -> None: ...

    async def find_names(self, user_id: str) -> bool: ...


class _DetectorSlot:
    """The process's one real detector, opened lazily off the event loop. A failed open is tried again only when
    the files change (checking them reads 200 MB)."""

    def __init__(self, models_dir: Path) -> None:
        self._models_dir = models_dir
        self._lock = asyncio.Lock()
        self._detector: NameDetector | None = None
        self._failed: tuple[tuple[str, int, int], ...] | None = None

    async def get(self) -> NameDetector | None:
        if self._detector is not None:
            return self._detector
        async with self._lock:
            signature = files_signature(self._models_dir)
            if self._detector is None and signature is not None and signature != self._failed:
                self._detector = await asyncio.to_thread(finder.load_detector, self._models_dir)
                self._failed = None if self._detector is not None else signature
        return self._detector


class _Kept(Generic[_T]):
    """One value per user, read again after ``PRIVACY_SOURCES_CACHE_S`` or once forgotten. A read that raised is
    never kept. Entries are replaced, never changed in place."""

    def __init__(self, read: Callable[[str], Awaitable[_T]]) -> None:
        self._read = read
        self._values: dict[str, tuple[float, _T]] = {}

    async def get(self, user_id: str) -> _T:
        kept = self._values.get(user_id)
        if kept is not None and _monotonic() - kept[0] < PRIVACY_SOURCES_CACHE_S:
            return kept[1]
        value = await self._read(user_id)
        self._values = {**self._values, user_id: (_monotonic(), value)}
        return value

    def forget(self, user_id: str) -> None:
        self._values = {key: item for key, item in self._values.items() if key != user_id}


class StorePrivacySources:
    """The gateway's sources: ``PrivateNameStore``, and the local name model from ``models_dir`` for a user who
    switched it on (``finder_mode="fake"``: a ``FakeDetector``, for tests and the scripted gateway). The model's finds
    go to ``suggestions`` (the gateway's ``SuggestionStore``); with none, they are dropped."""

    def __init__(self, store: _NameStore, models_dir: Path | None = None, finder_mode: str = "",
                 suggestions: _Suggester | None = None) -> None:
        self._store = store
        self._suggestions = suggestions
        self._fake: NameDetector | None = (finder.FakeDetector(dict(NAME_FINDER_FAKE_NAMES))
                                           if finder_mode == NAME_FINDER_FAKE else None)
        self._slot = _DetectorSlot(models_dir) if models_dir is not None else None
        self._names: _Kept[tuple[ListedName, ...]] = _Kept(lambda user_id: store.list(user_id))
        self._switch: _Kept[bool] = _Kept(lambda user_id: store.find_names(user_id))

    def forget(self, user_id: str) -> None:
        """Read the user's names and switch afresh on the next call (the privacy routes changed them)."""
        self._names.forget(user_id)
        self._switch.forget(user_id)

    async def names(self, user_id: str) -> tuple[ListedName, ...]:
        return await self._names.get(user_id)

    async def thread_map(self, user_id: str, thread_id: str) -> Mask:
        return await self._store.thread_map(user_id, thread_id)

    async def save_map(self, user_id: str, thread_id: str, mask: Mask) -> None:
        await self._store.save_map(user_id, thread_id, mask)

    async def detector(self, user_id: str) -> NameDetector | None:
        if (self._fake is None and self._slot is None) or not await self._switch.get(user_id):
            return None
        if self._fake is not None:
            return self._fake
        return await self._slot.get() if self._slot is not None else None

    async def suggest(self, user_id: str, finds: Iterable[tuple[str, str]]) -> None:
        if self._suggestions is not None:
            await self._suggestions.suggest(user_id, finds)


_installed: PrivacySources | None = None


def install(sources: PrivacySources | None) -> None:
    """Set (or, with None, clear) the process's sources."""
    global _installed
    _installed = sources


def installed() -> PrivacySources | None:
    return _installed


def forget_kept(user_id: str) -> None:
    """The privacy routes changed the user's names or switch: the installed sources read them afresh."""
    forget = getattr(_installed, "forget", None)
    if callable(forget):
        forget(user_id)
