"""The local name model's files (private names, Task 5): fetched once from a pinned Hugging Face revision, each
checked against its pinned size and sha256 before it is kept, and checked again before the model is opened."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from pathlib import Path
from typing import Awaitable, Callable

import httpx

from roost.privacy.constants import (
    NAME_FINDER_DOWNLOAD_CHUNK,
    NAME_FINDER_FILES,
    NAME_FINDER_MODEL,
    NAME_FINDER_REVISION,
    NAME_FINDER_SHA256,
    NAME_FINDER_URL,
)

logger = logging.getLogger(__name__)


class ModelDownloadError(RuntimeError):
    """A file could not be fetched, or it was not the pinned file."""


def file_url(remote: str) -> str:
    return NAME_FINDER_URL.format(model=NAME_FINDER_MODEL, revision=NAME_FINDER_REVISION, path=remote)


def files_present(models_dir: Path) -> bool:
    return all((models_dir / name).is_file() for name, _, _ in NAME_FINDER_FILES)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(NAME_FINDER_DOWNLOAD_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def _file_ok(path: Path, size: int, sha256: str) -> bool:
    return path.is_file() and path.stat().st_size == size and _sha256(path) == sha256


def files_verified(models_dir: Path) -> bool:
    """Every file is there with its pinned size and sha256."""
    return all(_file_ok(models_dir / name, size, NAME_FINDER_SHA256[name]) for name, _, size in NAME_FINDER_FILES)


def files_signature(models_dir: Path) -> tuple[tuple[str, int, int], ...] | None:
    """Each file's name, size and change time (None while one is missing): a cheap check for "the files changed"."""
    if not files_present(models_dir):
        return None
    return tuple((name, (models_dir / name).stat().st_size, (models_dir / name).stat().st_mtime_ns)
                 for name, _, _ in NAME_FINDER_FILES)


async def _fetch(client: httpx.AsyncClient, remote: str, target: Path, size: int, sha256: str) -> None:
    part = target.with_name(target.name + ".part")
    digest, written = hashlib.sha256(), 0
    try:
        async with client.stream("GET", file_url(remote), follow_redirects=True) as response:
            if response.status_code != httpx.codes.OK:
                raise ModelDownloadError(f"The name model's download answered {response.status_code}.")
            with part.open("wb") as handle:
                async for block in response.aiter_bytes(NAME_FINDER_DOWNLOAD_CHUNK):
                    written += len(block)
                    if written > size:
                        raise ModelDownloadError("The name model's file was larger than expected.")
                    digest.update(block)
                    handle.write(block)
        if written != size or digest.hexdigest() != sha256:
            raise ModelDownloadError("The name model's file was not the expected one.")
        part.replace(target)
    except httpx.HTTPError as error:
        raise ModelDownloadError(f"Couldn't download the name model ({type(error).__name__}).") from error
    finally:
        part.unlink(missing_ok=True)


async def download(models_dir: Path, client: httpx.AsyncClient) -> None:
    """Fetch every file that is missing or wrong; a file is kept only when its size and sha256 match the pins."""
    models_dir.mkdir(parents=True, exist_ok=True)
    for name, remote, size in NAME_FINDER_FILES:
        target = models_dir / name
        if not await asyncio.to_thread(_file_ok, target, size, NAME_FINDER_SHA256[name]):   # hashes ~200 MB
            await _fetch(client, remote, target, size, NAME_FINDER_SHA256[name])


Downloader = Callable[[Path], Awaitable[None]]


async def download_with_client(models_dir: Path) -> None:
    """The real downloader: one client, redirects followed, never a log of what was fetched."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, read=120.0)) as client:
        await download(models_dir, client)


class NameModelDownload:
    """The download as one background job per process: ``start`` while one runs does nothing, and the state
    (missing, downloading, ready or failed) is read from memory and the files. Turning the switch off keeps files."""

    def __init__(self, models_dir: Path, downloader: Downloader = download_with_client) -> None:
        self._models_dir = models_dir
        self._downloader = downloader
        self._task: asyncio.Task[None] | None = None
        self._failed = False

    @property
    def state(self) -> str:
        if self._task is not None and not self._task.done():
            return "downloading"
        if self._failed:
            return "failed"
        return "ready" if files_present(self._models_dir) else "missing"

    def start(self) -> None:
        """Begin the download unless the files are there or one is already running (a failed one is retried)."""
        if self.state in ("downloading", "ready"):
            return
        self._failed = False
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        try:
            await self._downloader(self._models_dir)
        except (ModelDownloadError, OSError) as error:
            self._failed = True
            logger.warning("The name model's download failed (%s).", type(error).__name__)
        except Exception as error:   # a job nobody awaits must still end in "failed", never vanish
            self._failed = True
            logger.warning("The name model's download failed unexpectedly (%s).", type(error).__name__)
