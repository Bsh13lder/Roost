"""One part spoken as it is made (docs/plans/2026-12-25-roost-faster-calls-design.md F1). ``PieceJob`` runs the
engine's whole generator in one worker thread (a model stays on the thread it started on), cuts its sound into
pieces at quiet points and hands them to the response. The job, not the response, holds the speaking lock, so a
listener that leaves only sets a flag: the model stops at its next chunk and then the lock is free."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator

from roost.voice.pieces import END_FRAME, cut_piece, frame
from roost.voice.wav import encode_wav

logger = logging.getLogger(__name__)
Chunks = Callable[[], Iterator[tuple[int, bytes]]]   # (sample rate, 16-bit mono samples), as they are made


def pieces_of(chunks: Iterator[tuple[int, bytes]], stopped: Callable[[], bool] = lambda: False) -> Iterator[bytes]:
    """The chunks' sound as WAV pieces, each cut where it is quiet; the last one is whatever is left."""
    pending, index, rate = b"", 0, 0
    for rate, chunk in chunks:
        if stopped():
            return
        pending += chunk
        piece, pending = cut_piece(pending, rate, index)
        if piece is not None:
            index += 1
            yield encode_wav(piece, rate)
    if pending and rate:
        yield encode_wav(pending, rate)


class PieceJob:
    """The work behind one ``/speak-stream``; make it inside a running loop."""

    def __init__(self, chunks: Chunks, lock: asyncio.Lock) -> None:
        self._chunks = chunks
        self._stop = threading.Event()
        self._out: asyncio.Queue[bytes | Exception | None] = asyncio.Queue()
        self._loop = asyncio.get_running_loop()
        self.started = time.monotonic()
        self.first_s: float | None = None
        self._task = asyncio.create_task(self._run(lock))

    async def _run(self, lock: asyncio.Lock) -> None:
        async with lock:
            if not self._stop.is_set():
                await asyncio.to_thread(self._make)

    def _put(self, item: bytes | Exception | None) -> None:
        self._loop.call_soon_threadsafe(self._out.put_nowait, item)

    def _make(self) -> None:
        try:
            for wav in pieces_of(self._chunks(), self._stop.is_set):
                self._put(wav)
            self._put(None)
        except Exception as exc:   # handed to the response, which answers 500 or ends with no END_FRAME
            self._put(exc)

    async def first(self) -> bytes | None:
        """The first piece (``None``: nothing to say); raises what the engine raised."""
        item = await self._out.get()
        self.first_s = time.monotonic() - self.started
        if isinstance(item, Exception):
            raise item
        return item

    async def frames(self, first: bytes | None) -> AsyncIterator[bytes]:
        """``first`` and the rest as frames; ``END_FRAME`` only when the part was made whole."""
        item: bytes | Exception | None = first
        try:
            while item is not None:
                if isinstance(item, Exception):
                    logger.warning("voice: a part stopped while it was made: %s", type(item).__name__)
                    return
                yield frame(item)
                item = await self._out.get()
            yield END_FRAME
        finally:
            self.stop()

    def stop(self) -> None:
        self._stop.set()

    async def finished(self) -> None:
        await self._task
