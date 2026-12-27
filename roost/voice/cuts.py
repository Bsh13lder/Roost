"""A long recording cut into pieces at quiet places, so each fits what one hearing takes (hear_voice, 2026-12-26).
Pure: 16-bit mono PCM in, the same bytes back in order. Imported by the gateway and the voice service."""

from __future__ import annotations

import numpy as np

from roost.voice.constants import VOICE_CUT_FROM_SHARE, VOICE_CUT_WINDOW_S

_SAMPLE_BYTES = 2


def cut_quiet(pcm: bytes, rate: int, max_s: float) -> tuple[bytes, ...]:
    """``pcm`` in pieces of at most ``max_s`` seconds, each cut in the middle of the quietest moment of its last
    part. A sound with no quiet moment is cut at its softest one."""
    most = int(max_s * rate)
    window = int(VOICE_CUT_WINDOW_S * rate)
    samples = np.frombuffer(pcm[:len(pcm) - len(pcm) % _SAMPLE_BYTES], dtype="<i2").astype(np.float64)
    pieces: list[bytes] = []
    start = 0
    while len(samples) - start > most:
        first = start + int(most * VOICE_CUT_FROM_SHARE)
        starts = range(first, start + most - window, window // 2)
        softest = min(starts, key=lambda at: float(np.square(samples[at:at + window]).mean()))
        end = softest + window // 2
        pieces.append(pcm[start * _SAMPLE_BYTES:end * _SAMPLE_BYTES])
        start = end
    return (*pieces, pcm[start * _SAMPLE_BYTES:])
