"""Pieces (docs/plans/2026-12-25-roost-faster-calls-design.md F1): a voice still being made is cut where it is
quiet, so a call can play the start while the rest is made. A cut falls in the middle of a quiet window, between
words; a run with none is never cut inside a word. ``frame`` and ``END_FRAME`` are how the pieces travel from the
voice service to the gateway: a 4-byte length, then that WAV, and a zero length once the part is whole. Pure,
standard library only."""

from __future__ import annotations

import math
import struct
from array import array
from typing import Final

from roost.voice.constants import (
    VOICE_PIECE_DIP_RATIO,
    VOICE_PIECE_MAX_S,
    VOICE_PIECE_MIN_S,
    VOICE_PIECE_QUIET_RMS,
    VOICE_PIECE_WINDOW_MS,
)

_SAMPLE_BYTES: Final = 2
_LENGTH: Final = struct.Struct("<I")
LENGTH_BYTES: Final = _LENGTH.size
END_FRAME: Final = _LENGTH.pack(0)


def piece_min_s(index: int) -> float:
    """The least length of piece ``index``: the first is short (the sound starts soon), later ones have few joins."""
    return VOICE_PIECE_MIN_S[min(index, len(VOICE_PIECE_MIN_S) - 1)]


def _rms(samples: array) -> float:
    return math.sqrt(sum(value * value for value in samples) / len(samples)) if samples else 0.0


def _quiet_window(samples: array, start: int, size: int) -> int | None:
    """The first window from ``start`` that is quiet all through."""
    for at in range(start, len(samples) - size + 1, size // 2):
        if _rms(samples[at:at + size]) <= VOICE_PIECE_QUIET_RMS:
            return at
    return None


def _dip(samples: array, start: int, size: int) -> int | None:
    """The quietest window from ``start``, when it is well under the run's own loudness."""
    windows = [(_rms(samples[at:at + size]), at) for at in range(start, len(samples) - size + 1, size // 2)]
    if not windows:
        return None
    level, at = min(windows)
    return at if level <= _rms(samples) * VOICE_PIECE_DIP_RATIO else None


def cut_piece(pcm: bytes, rate: int, index: int) -> tuple[bytes | None, bytes]:
    """Piece ``index`` cut from the start of ``pcm`` (16-bit mono) and what is left; ``(None, pcm)`` while there is
    no good place to cut yet."""
    samples = array("h", pcm[:len(pcm) - len(pcm) % _SAMPLE_BYTES])
    size = rate * VOICE_PIECE_WINDOW_MS // 1000
    start = int(piece_min_s(index) * rate)
    at = _quiet_window(samples, start, size)
    if at is None and len(samples) >= VOICE_PIECE_MAX_S * rate:
        at = _dip(samples, start, size)
    if at is None:
        return None, pcm
    cut = (at + size // 2) * _SAMPLE_BYTES
    return pcm[:cut], pcm[cut:]


def frame(wav: bytes) -> bytes:
    """One piece as it travels: its length, then its bytes."""
    return _LENGTH.pack(len(wav)) + wav


def frame_length(head: bytes) -> int:
    """The length a 4-byte head names; 0 is the end."""
    return int(_LENGTH.unpack(head)[0])
