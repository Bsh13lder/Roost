"""The real engine: Qwen3-ASR for hearing (a Georgian-trained Whisper for Georgian, which it can't hear) and
Qwen3-TTS CustomVoice for speaking, through mlx-audio on the Mac's GPU. Only the voice service imports this module
(its venv alone has mlx-audio); the models are fetched once at the pinned revisions into ``HF_HOME`` and loaded on
first use. The Georgian one (3 GB) is fetched only by ``make voice-georgian``, never while someone waits. Nothing it
hears or says is written to disk.

Not covered by the test suite (it needs Apple's GPU and the models); ``make voice-install`` ends with a real check."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import replace
from math import gcd
from typing import Any

import numpy as np

from roost.voice.constants import (
    GEORGIAN,
    VOICE_GEORGIAN_CODE,
    VOICE_GEORGIAN_FILES,
    VOICE_GEORGIAN_IDLE_UNLOAD_S,
    VOICE_GEORGIAN_MODEL,
    VOICE_GEORGIAN_PIECE_S,
    VOICE_GEORGIAN_REVISION,
    VOICE_GEORGIAN_TAIL_S,
    VOICE_GEORGIAN_TOKENS,
    VOICE_HEAR_MODEL,
    VOICE_HEAR_REVISION,
    VOICE_IDLE_UNLOAD_S,
    VOICE_SPEAK_MODEL,
    VOICE_SPEAK_REVISION,
    VOICE_STREAM_EVERY_S,
)
from roost.voice.cuts import cut_quiet
from roost.voice.envelope import HearHint, context_prompt
from roost.voice.wav import WavInfo, encode_wav
from roost.voice_host.engine import ModelSlot

logger = logging.getLogger(__name__)

_HEAR_RATE = 16000
_PCM_SCALE = 32767.0
_LANGUAGE = "auto"   # the speaking model reads the language itself


def _local_copy(repo: str, revision: str) -> str:
    from huggingface_hub import snapshot_download

    return snapshot_download(repo, revision=revision)


def georgian_copy(*, fetch: bool) -> str:
    """The Georgian model's folder; without ``fetch`` it must be there already (``LocalEntryNotFoundError``)."""
    from huggingface_hub import snapshot_download

    return snapshot_download(VOICE_GEORGIAN_MODEL, revision=VOICE_GEORGIAN_REVISION,
                             allow_patterns=list(VOICE_GEORGIAN_FILES), local_files_only=not fetch)


def _load_hear() -> Any:
    from mlx_audio.stt import load

    return load(_local_copy(VOICE_HEAR_MODEL, VOICE_HEAR_REVISION))


def _load_speak() -> Any:
    from mlx_audio.tts.utils import load_model

    return load_model(_local_copy(VOICE_SPEAK_MODEL, VOICE_SPEAK_REVISION))


def _load_georgian() -> Any:
    from mlx_audio.stt import load

    return load(georgian_copy(fetch=False))


def _samples(recording: WavInfo) -> np.ndarray:
    pcm = np.frombuffer(recording.data, dtype="<i2").astype(np.float32) / _PCM_SCALE
    if recording.rate == _HEAR_RATE:
        return pcm
    from scipy.signal import resample_poly

    step = gcd(_HEAR_RATE, recording.rate)
    return resample_poly(pcm, _HEAR_RATE // step, recording.rate // step).astype(np.float32)


def _pcm(audio: np.ndarray) -> bytes:
    return (np.clip(audio, -1.0, 1.0) * _PCM_SCALE).astype("<i2").tobytes()


class MlxEngine:
    def __init__(self) -> None:
        self._hear: ModelSlot[Any] = ModelSlot("hear", _load_hear, VOICE_IDLE_UNLOAD_S)
        self._speak: ModelSlot[Any] = ModelSlot("speak", _load_speak, VOICE_IDLE_UNLOAD_S)
        self._georgian: ModelSlot[Any] = ModelSlot("georgian", _load_georgian, VOICE_GEORGIAN_IDLE_UNLOAD_S)

    def _slots(self) -> tuple[ModelSlot[Any], ...]:
        return self._hear, self._speak, self._georgian

    def hear(self, recording: WavInfo, hint: HearHint = HearHint()) -> str:
        """Voice tuning D1/D2: the hint's terms go to Qwen3-ASR as its ``system_prompt`` (what it reads before it
        writes; measured to fix names and site names), and a chosen language as its ``language``; ``None`` lets the
        model read the language itself. Georgian goes to its own model."""
        if hint.language == GEORGIAN:
            return self._hear_georgian(recording)
        result = self._hear.get().generate(_samples(recording), language=hint.language,
                                           system_prompt=context_prompt(hint))
        return str(result.text).strip()

    def _hear_georgian(self, recording: WavInfo) -> str:
        """In pieces the model takes whole, with one plain pass each: its usual retries mistake Georgian's many bytes
        a letter for a loop. Given silence, a hum or a click it makes a sentence up (measured), so a piece is heard only
        when Qwen3-ASR hears a voice in it, and words timed at a piece's very end or after it are dropped."""
        model = self._georgian.get()
        said: list[str] = []
        for piece in cut_quiet(recording.data, recording.rate, VOICE_GEORGIAN_PIECE_S):
            sound = _samples(replace(recording, data=piece))
            if not str(self._hear.get().generate(sound).text).strip():
                continue
            result = model.generate(sound, language=VOICE_GEORGIAN_CODE, temperature=0.0,
                                    compression_ratio_threshold=None, logprob_threshold=None,
                                    condition_on_previous_text=False, sample_len=VOICE_GEORGIAN_TOKENS)
            end = len(sound) / _HEAR_RATE - VOICE_GEORGIAN_TAIL_S
            said += [str(part["text"]).strip() for part in result.segments or () if part["start"] < end]
        return " ".join(text for text in said if text)

    def speak(self, text: str, speaker: str, instruct: str | None) -> bytes:
        model = self._speak.get()
        pieces = [np.array(r.audio) for r in model.generate_custom_voice(
            text=text, speaker=speaker, language=_LANGUAGE, instruct=instruct)]
        return encode_wav(_pcm(np.concatenate(pieces) if pieces else np.zeros(1, np.float32)), int(model.sample_rate))

    def speak_stream(self, text: str, speaker: str, instruct: str | None) -> Iterator[tuple[int, bytes]]:
        """The same voice, handed over every ``VOICE_STREAM_EVERY_S`` of sound while the rest is made."""
        model = self._speak.get()
        for r in model.generate_custom_voice(text=text, speaker=speaker, language=_LANGUAGE, instruct=instruct,
                                             stream=True, streaming_interval=VOICE_STREAM_EVERY_S):
            yield int(model.sample_rate), _pcm(np.array(r.audio))

    def warm(self) -> None:
        """Load both models now (a call is about to start), so the first answer doesn't wait ~25 s."""
        self._hear.get()
        self._speak.get()

    def loaded(self) -> list[str]:
        return [slot.name for slot in self._slots() if slot.loaded]

    def unload_idle(self, now: float) -> None:
        dropped = [slot.name for slot in self._slots() if slot.unload_idle(now)]
        if dropped:
            import mlx.core as mx

            mx.clear_cache()
            logger.info("voice: unloaded %s after idle", ", ".join(dropped))
