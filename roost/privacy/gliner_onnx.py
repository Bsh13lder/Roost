"""A GLiNER span model run with ONNX Runtime and a ``tokenizers`` tokenizer: finds people's names and street
addresses in a text (private names, Task 5). Roost's own small pre- and post-processing, written to match the
GLiNER library's span models (``markerV0``, first-subtoken pooling, whitespace word splitter): the prompt is
``<<ENT>> label … <<SEP>>`` before the text's words, every span of up to ``max_width`` words is scored for each
label, and spans above the threshold are kept best first, never overlapping. No PyTorch.

Only ``numpy``, ``onnxruntime`` and ``tokenizers`` are imported, and only when a model is loaded."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from roost.privacy.constants import NAME_FINDER_WORD_MAX_CHARS
from roost.privacy.detect import Found

ENT_TOKEN = "<<ENT>>"
SEP_TOKEN = "<<SEP>>"
# The GLiNER library's WhitespaceTokenSplitter.
_WORD = re.compile(r"\w+(?:[-_]\w+)*|\S")


@dataclass(frozen=True)
class GlinerSettings:
    """``labels``: (the label the model is prompted with, the kind it becomes), in prompt order."""

    labels: tuple[tuple[str, str], ...]
    threshold: float
    max_width: int
    chunk_words: int
    max_tokens: int
    word_max_chars: int = NAME_FINDER_WORD_MAX_CHARS   # a longer "word" (a key, a hash) is never a name: skipped


@dataclass(frozen=True)
class _Word:
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class _Span:
    first: int      # word index, inclusive
    last: int       # word index, inclusive
    label: int
    score: float


def split_words(text: str) -> tuple[_Word, ...]:
    return tuple(_Word(match.start(), match.end(), match.group()) for match in _WORD.finditer(text))


def chunks(words: tuple[_Word, ...], size: int) -> tuple[tuple[_Word, ...], ...]:
    return tuple(words[index:index + size] for index in range(0, len(words), size))


def prompt_words(labels: tuple[str, ...]) -> tuple[str, ...]:
    parts: list[str] = []
    for label in labels:
        parts = [*parts, ENT_TOKEN, label]
    return (*parts, SEP_TOKEN)


def words_mask(word_ids: list[int | None], prompt_len: int) -> list[int]:
    """1-based word numbers on each text word's first subtoken; 0 elsewhere (specials, the prompt, later pieces)."""
    mask: list[int] = []
    previous: int | None = None
    for word_id in word_ids:
        first = word_id is not None and word_id != previous and word_id >= prompt_len
        mask.append(word_id - prompt_len + 1 if first and word_id is not None else 0)
        previous = word_id
    return mask


def greedy_spans(candidates: list[_Span]) -> tuple[_Span, ...]:
    """Best first; a span that overlaps a kept one is dropped (the library's ``flat_ner``)."""
    kept: list[_Span] = []
    for span in sorted(candidates, key=lambda item: item.score, reverse=True):
        if all(span.last < other.first or span.first > other.last for other in kept):
            kept.append(span)
    return tuple(sorted(kept, key=lambda item: item.first))


class GlinerOnnx:
    """``find(text)``: the ``person`` and ``address`` spans the model scores above the threshold. Sync, CPU."""

    def __init__(self, model_path: Path, tokenizer_path: Path, settings: GlinerSettings) -> None:
        import onnxruntime
        from tokenizers import Tokenizer

        options = onnxruntime.SessionOptions()
        options.log_severity_level = 3
        self._session = onnxruntime.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
        self._tokenizer = Tokenizer.from_file(str(tokenizer_path))
        self._tokenizer.no_truncation()
        self._tokenizer.no_padding()
        self._settings = settings
        self._prompt = prompt_words(tuple(label for label, _ in settings.labels))

    def find(self, text: str) -> tuple[Found, ...]:
        words = tuple(word for word in split_words(text) if len(word.text) <= self._settings.word_max_chars)
        found: list[Found] = []
        for part in chunks(words, self._settings.chunk_words):
            found.extend(self._find_in(text, part))
        return tuple(found)

    def _find_in(self, text: str, words: tuple[_Word, ...]) -> tuple[Found, ...]:
        inputs = self._inputs(words)
        if inputs is None:   # too many subtokens for the model: score each half; one word alone is skipped
            if len(words) == 1:
                return ()
            half = len(words) // 2
            return (*self._find_in(text, words[:half]), *self._find_in(text, words[half:]))
        logits = self._session.run(["logits"], inputs)[0]
        spans = greedy_spans(self._candidates(logits[0], len(words)))
        kinds = tuple(kind for _, kind in self._settings.labels)
        return tuple(Found(kinds[span.label], words[span.first].start, words[span.last].end,
                           text[words[span.first].start:words[span.last].end]) for span in spans)

    def _inputs(self, words: tuple[_Word, ...]) -> dict[str, Any] | None:
        import numpy as np

        encoding = self._tokenizer.encode([*self._prompt, *(word.text for word in words)], is_pretokenized=True)
        if len(encoding.ids) > self._settings.max_tokens:
            return None
        count, width = len(words), self._settings.max_width
        starts = np.repeat(np.arange(count), width)
        ends = starts + np.tile(np.arange(width), count)
        valid = ends < count
        span_idx = np.stack([starts * valid, ends * valid], axis=1)
        return {
            "input_ids": np.array([encoding.ids], dtype=np.int64),
            "attention_mask": np.array([encoding.attention_mask], dtype=np.int64),
            "words_mask": np.array([words_mask(encoding.word_ids, len(self._prompt))], dtype=np.int64),
            "text_lengths": np.array([[count]], dtype=np.int64),
            "span_idx": span_idx[np.newaxis].astype(np.int64),
            "span_mask": valid[np.newaxis],
        }

    def _candidates(self, logits: Any, count: int) -> list[_Span]:
        import numpy as np

        scores = 1.0 / (1.0 + np.exp(-logits))   # [words, max_width, labels]
        firsts, widths, labels = np.nonzero(scores > self._settings.threshold)
        return [_Span(int(first), int(first + width), int(label), float(scores[first, width, label]))
                for first, width, label in zip(firsts, widths, labels) if first + width < count]
