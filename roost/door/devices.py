"""The device list: the phones whose certificates the door lets in.

``devices.json`` is written by the gateway and read by the door, which may be
another process, so every write is a whole-file swap and a reader that meets
a broken file keeps the last good set instead of letting everyone, or no
one it knew, in. It holds ids, a fixed label Roost made and a fingerprint:
no user content.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from roost.constants import DOOR_FINGERPRINT_HEX_CHARS, DOOR_TEXT_MAX_CHARS
from roost.door.paths import DoorError, DoorPaths, write_private

logger = logging.getLogger(__name__)

_FINGERPRINT = re.compile(rf"[0-9a-f]{{{DOOR_FINGERPRINT_HEX_CHARS}}}")
_DEVICES_KEY = "devices"


@dataclass(frozen=True)
class Device:
    """One phone that may come in: whose it is, Roost's own label for it, its certificate's fingerprint."""

    id: str
    user_id: str
    label: str
    fingerprint: str
    created_at: str

    def __post_init__(self) -> None:
        for name in ("id", "user_id", "label", "created_at"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value or len(value) > DOOR_TEXT_MAX_CHARS:
                raise DoorError(f"A phone's {name} is missing or too long.")
        if not isinstance(self.fingerprint, str) or not _FINGERPRINT.fullmatch(self.fingerprint):
            raise DoorError("A phone's fingerprint must be a sha256 in lowercase hex.")


@dataclass(frozen=True)
class _Cached:
    stamp: tuple[int, int, int]
    fingerprints: frozenset[str]


@dataclass(frozen=True)
class _File:
    devices: tuple[Device, ...]


_FILE = TypeAdapter(_File)
_last_good: dict[Path, _Cached] = {}
_warned: dict[Path, tuple[int, int, int] | None] = {}  # the stamp of the broken file already logged


def _parse(raw: str) -> tuple[Device, ...]:
    try:
        return _FILE.validate_json(raw, strict=True).devices
    except (ValidationError, ValueError) as exc:
        raise DoorError("The list of phones can't be read.") from exc


def _read(paths: DoorPaths) -> tuple[Device, ...]:
    try:
        raw = paths.devices.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ()
    except (OSError, UnicodeDecodeError) as exc:
        raise DoorError("The list of phones can't be read.") from exc
    return _parse(raw)


def _write(paths: DoorPaths, devices: tuple[Device, ...]) -> None:
    body = json.dumps({_DEVICES_KEY: [asdict(device) for device in devices]}, indent=2) + "\n"
    write_private(paths, paths.devices, body.encode("utf-8"))


class DeviceList:
    """The phones in ``devices.json``. Every change is a new whole file."""

    @staticmethod
    def load(paths: DoorPaths) -> tuple[Device, ...]:
        """Every phone, oldest first. No file yet is no phones; a broken file raises DoorError."""
        return _read(paths)

    @staticmethod
    def add(paths: DoorPaths, device: Device) -> None:
        current = _read(paths)
        if any(device.id == other.id or device.fingerprint == other.fingerprint for other in current):
            raise DoorError("That phone is already in the list.")
        _write(paths, (*current, device))

    @staticmethod
    def remove(paths: DoorPaths, user_id: str, device_id: str) -> bool:
        """Take one of this user's phones out. False when it isn't theirs or isn't there."""
        current = _read(paths)
        kept = tuple(d for d in current if not (d.id == device_id and d.user_id == user_id))
        if len(kept) == len(current):
            return False
        _write(paths, kept)
        return True


def _stamp(path: Path) -> tuple[int, int, int] | None:
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return (stat.st_mtime_ns, stat.st_size, stat.st_ino)


def _warn_once(path: Path, stamp: tuple[int, int, int] | None, exc: Exception) -> None:
    """Log a file that can't be read once per change of it: the door asks on every handshake."""
    if path in _warned and _warned[path] == stamp:
        return
    _warned[path] = stamp
    logger.warning("door: the device list can't be read (%s); keeping the last good set", type(exc).__name__)


def allowed_fingerprints(paths: DoorPaths) -> frozenset[str]:
    """The fingerprints the door lets in, read again only when the file changed.

    A file that can't be read keeps the last good set; with no earlier good
    read it lets nobody in. It never raises.
    """
    path = paths.devices
    cached = _last_good.get(path)
    stamp: tuple[int, int, int] | None = None
    try:
        stamp = _stamp(path)
        if stamp is None:
            _last_good.pop(path, None)
            _warned.pop(path, None)
            return frozenset()
        if cached is not None and cached.stamp == stamp:
            return cached.fingerprints
        fresh = _Cached(stamp=stamp, fingerprints=frozenset(d.fingerprint for d in _read(paths)))
    except (DoorError, OSError) as exc:
        _warn_once(path, stamp, exc)
        return cached.fingerprints if cached is not None else frozenset()
    _last_good[path] = fresh
    _warned.pop(path, None)
    return fresh.fingerprints
