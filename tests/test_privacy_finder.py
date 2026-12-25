"""The local name model (private names, Task 5): the fake and cached detectors, the common-word rule, the model's
files and download, Roost's own GLiNER processing, and the sources that hand a detector to the privacy pass. Nothing
here downloads a model; ``test_gliner_onnx_on_fixture`` (marked ``model``) runs the real one when its files exist."""

from __future__ import annotations

import hashlib
import json
import os
import statistics
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import pytest

from roost.privacy import finder as finder_mod
from roost.privacy import model_files
from roost.privacy import sources as privacy_sources
from roost.privacy.constants import NAME_FINDER_CACHE_ENTRIES, NAME_FINDER_LABELS
from roost.privacy.detect import Found
from roost.privacy.finder import CachedDetector, CommonWordGuard, FakeDetector, load_detector
from roost.privacy.gliner_onnx import (
    GlinerOnnx, GlinerSettings, _Span, greedy_spans, prompt_words, split_words, words_mask,
)

FIXTURE = Path(__file__).parent / "fixtures" / "privacy" / "cafe_texts.json"
# Person recall of the chosen model and threshold on the fixture, with the common-word rule (the benchmark).
BENCH_PERSON_RECALL = 0.98
BENCH_MS_MAX = 150


class Counting:
    def __init__(self, found=()):
        self.found = tuple(found)
        self.calls: list[str] = []

    def find(self, text):
        self.calls.append(text)
        return self.found


def test_fake_detector_marks_names():
    fake = FakeDetector({"Ana Ruiz": "person", "Calle Falsa 3": "address"})
    text = "Ana Ruiz vive en Calle Falsa 3; Ana Ruiz llega tarde."
    assert fake.find(text) == (
        Found("person", 0, 8, "Ana Ruiz"),
        Found("address", 17, 30, "Calle Falsa 3"),
        Found("person", 32, 40, "Ana Ruiz"),
    )
    assert fake.find("nada") == ()


def test_cache_runs_inner_once_per_text():
    inner = Counting((Found("person", 0, 3, "Ana"),))
    cached = CachedDetector(inner, b"k" * 32)
    assert cached.find("Ana va") == cached.find("Ana va") == (Found("person", 0, 3, "Ana"),)
    cached.find("Ana viene")
    assert inner.calls == ["Ana va", "Ana viene"]


def test_cache_scores_each_paragraph_once_and_keeps_offsets():
    fake = FakeDetector({"Ana": "person", "Luis": "person"})
    seen: list[str] = []

    class Spy:
        def find(self, text):
            seen.append(text)
            return fake.find(text)

    cached = CachedDetector(Spy(), b"k" * 32)
    text = "Ask Ana.\n\n  Then Luis  \n\nend"
    assert cached.find(text) == fake.find(text)
    assert seen == ["Ask Ana.", "Then Luis", "end"]
    changed = "Ask Ana.\n\nNow Luis\n\nend"
    assert cached.find(changed) == fake.find(changed)
    assert seen[3:] == ["Now Luis"]
    assert cached.find("") == cached.find(" \n\n ") == ()


def test_cache_keeps_other_paragraphs_when_one_fails(caplog):
    fake = FakeDetector({"Ana": "person", "Luis": "person"})
    calls: list[str] = []

    class Flaky:
        def find(self, text):
            calls.append(text)
            if "boom" in text:
                raise RuntimeError(f"failed on {text}")
            return fake.find(text)

    cached = CachedDetector(Flaky(), b"k" * 32)
    text = "Ask Ana.\n\nboom Luis\n\nThen Luis"
    assert [f.value for f in cached.find(text)] == ["Ana", "Luis"]
    assert cached.find(text)[1].start == text.index("Then Luis") + 5
    assert calls.count("boom Luis") == 2   # a failure is never cached: the next request scores it again
    assert calls.count("Ask Ana.") == 1     # the parts that scored stay cached
    assert "RuntimeError" in caplog.text and "boom" not in caplog.text and "Luis" not in caplog.text


def test_cache_forgets_the_oldest_past_its_size():
    inner = Counting()
    cached = CachedDetector(inner, b"k" * 32, entries=2)
    for text in ("a", "b", "a", "c", "b"):
        cached.find(text)
    assert inner.calls == ["a", "b", "c", "b"]
    assert NAME_FINDER_CACHE_ENTRIES == 2000


def test_model_finds_skip_lowercase_words():
    text = "Rosa es el color. Dile a Rosa que la luz y rosa Gil. ¿Paz viene? Luz Martín, y ana."
    found = (
        Found("person", 0, 4, "Rosa"),            # starts the text: a word
        Found("person", 25, 29, "Rosa"),          # capitalised mid-sentence: a name
        Found("person", 37, 40, "luz"),           # lower case: a word
        Found("person", 43, 51, "rosa Gil"),      # not just the word: kept
        Found("person", 54, 57, "Paz"),           # after "¿": starts a sentence
        Found("person", 65, 75, "Luz Martín"),    # kept
        Found("person", 79, 82, "ana"),           # not a common word: kept
        Found("address", 37, 40, "luz"),          # only people are checked
    )
    guard = CommonWordGuard(Counting(found))
    assert [f.value for f in guard.find(text)] == ["Rosa", "rosa Gil", "Luz Martín", "ana", "luz"]
    assert guard.find(text)[0].start == 25


def _write(folder: Path, files: dict[str, bytes]) -> None:
    for name, data in files.items():
        (folder / name).write_bytes(data)


def _pin(monkeypatch, files: dict[str, bytes]) -> None:
    monkeypatch.setattr(model_files, "NAME_FINDER_FILES",
                        tuple((name, f"remote/{name}", len(data)) for name, data in files.items()))
    monkeypatch.setattr(model_files, "NAME_FINDER_SHA256",
                        {name: hashlib.sha256(data).hexdigest() for name, data in files.items()})


FILES = {"model.onnx": b"model bytes", "tokenizer.json": b"{}"}


def test_load_detector_none_when_files_missing_or_hash_wrong(tmp_path, monkeypatch):
    _pin(monkeypatch, FILES)
    monkeypatch.setattr(finder_mod, "GlinerOnnx", lambda model, tokenizer, settings: Counting())
    assert load_detector(tmp_path) is None
    _write(tmp_path, {**FILES, "model.onnx": b"other bytes"})
    assert load_detector(tmp_path) is None
    _write(tmp_path, FILES)
    loaded = load_detector(tmp_path)
    assert isinstance(loaded, CachedDetector)
    assert model_files.files_present(tmp_path)


def test_load_detector_none_when_the_model_will_not_open(tmp_path, monkeypatch, caplog):
    _pin(monkeypatch, FILES)
    _write(tmp_path, FILES)

    def broken(model, tokenizer, settings):
        raise RuntimeError("bad onnx")

    monkeypatch.setattr(finder_mod, "GlinerOnnx", broken)
    assert load_detector(tmp_path) is None
    assert "RuntimeError" in caplog.text


async def test_download_writes_checked_files(tmp_path, monkeypatch):
    _pin(monkeypatch, FILES)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=FILES[request.url.path.rsplit("/", 1)[1]])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await model_files.download(tmp_path / "names", client)
    assert model_files.files_verified(tmp_path / "names")
    assert seen[0].startswith("https://huggingface.co/knowledgator/gliner-pii-base-v1.0/resolve/61726e0")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await model_files.download(tmp_path / "names", client)   # already there: nothing fetched
    assert len(seen) == 2


@pytest.mark.parametrize("body", [b"tampered!!!", b"far too many bytes for this file"])
async def test_download_refuses_a_wrong_or_oversized_file(tmp_path, monkeypatch, body):
    _pin(monkeypatch, FILES)
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=body))) as c:
        with pytest.raises(model_files.ModelDownloadError):
            await model_files.download(tmp_path, c)
    assert list(tmp_path.iterdir()) == []


async def test_download_refuses_an_http_error(tmp_path, monkeypatch):
    _pin(monkeypatch, FILES)
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404))) as c:
        with pytest.raises(model_files.ModelDownloadError):
            await model_files.download(tmp_path, c)
    assert not model_files.files_present(tmp_path)


def test_split_words_and_mask():
    words = split_words("Hola, María-José!")
    assert [(w.text, w.start, w.end) for w in words] == [("Hola", 0, 4), (",", 4, 5), ("María-José", 6, 16),
                                                         ("!", 16, 17)]
    # [CLS] <<ENT>> person <<SEP>> Ho la , Mar ia [SEP]
    assert words_mask([None, 0, 1, 2, 3, 3, 4, 5, 5, None], 3) == [0, 0, 0, 0, 1, 0, 2, 3, 0, 0]


def test_greedy_spans_keep_the_best_without_overlap():
    spans = [_Span(0, 1, 0, 0.6), _Span(1, 1, 0, 0.9), _Span(3, 4, 1, 0.7), _Span(4, 4, 0, 0.5)]
    assert greedy_spans(spans) == (_Span(1, 1, 0, 0.9), _Span(3, 4, 1, 0.7))


class _Tokenizer:
    """One token per word plus [CLS] and [SEP]."""

    def encode(self, words, is_pretokenized):
        ids = [1, *range(10, 10 + len(words)), 2]
        return SimpleNamespace(ids=ids, attention_mask=[1] * len(ids),
                               word_ids=[None, *range(len(words)), None])


class _Session:
    """Scores the span (first word, one word wide) of label 0 high, and records each call's word count."""

    def __init__(self):
        self.counts: list[int] = []

    def run(self, names, inputs):
        count = int(inputs["text_lengths"][0, 0])
        self.counts.append(count)
        assert inputs["span_idx"].shape == (1, count * 2, 2)
        assert inputs["words_mask"].max() == count
        logits = np.full((1, count, 2, 2), -9.0, dtype=np.float32)
        logits[0, 0, 0, 0] = 9.0
        logits[0, count - 1, 1, 1] = 9.0   # runs past the end: never a candidate
        return [logits]


def _gliner(max_tokens=512, chunk_words=200):
    settings = GlinerSettings(NAME_FINDER_LABELS, 0.5, 2, chunk_words, max_tokens)
    model = GlinerOnnx.__new__(GlinerOnnx)
    model._session, model._tokenizer, model._settings = _Session(), _Tokenizer(), settings
    model._prompt = prompt_words(("person", "address"))
    assert model._prompt == ("<<ENT>>", "person", "<<ENT>>", "address", "<<SEP>>")
    return model


def test_gliner_onnx_maps_spans_back_to_the_text():
    model = _gliner()
    assert model.find("Ana come pan") == (Found("person", 0, 3, "Ana"),)
    assert model.find("   ") == ()


def test_gliner_onnx_splits_long_texts():
    model = _gliner(chunk_words=3)
    assert [f.value for f in model.find("Ana come pan Luis bebe")] == ["Ana", "Luis"]
    model = _gliner(max_tokens=9)   # 5 prompt words + 2 specials leave room for 2 words
    assert [f.value for f in model.find("Ana come pan Luis")] == ["Ana", "pan"]
    assert model._session.counts == [2, 2]


class _LongTokenizer(_Tokenizer):
    """A word of more than 20 characters becomes one sub-token per character."""

    def encode(self, words, is_pretokenized):
        word_ids: list[int | None] = [None]
        for index, word in enumerate(words):
            word_ids.extend([index] * (len(word) if len(word) > 20 else 1))
        word_ids.append(None)
        return SimpleNamespace(ids=list(range(len(word_ids))), attention_mask=[1] * len(word_ids), word_ids=word_ids)


def test_gliner_onnx_scores_a_text_with_a_huge_token():
    model = _gliner(max_tokens=40)
    model._tokenizer = _LongTokenizer()
    key = "a" * 5000
    assert [f.value for f in model.find(f"Ana {key}")] == ["Ana"]
    assert model.find(key) == ()          # alone it is skipped, never sent past the model's budget
    assert all(count <= 2 for count in model._session.counts)


def test_gliner_onnx_never_sends_a_word_over_the_budget():
    model = _gliner(max_tokens=30)
    model._tokenizer = _LongTokenizer()
    assert model.find("b" * 50) == ()     # under the char cap, but too many sub-tokens on its own
    assert model._session.counts == []


class _Store:
    def __init__(self, on: bool):
        self.on = on

    async def find_names(self, user_id):
        return self.on


async def test_sources_hand_out_a_detector_only_when_switched_on(tmp_path, monkeypatch):
    loads: list[Path] = []

    def fake_load(models_dir):
        loads.append(models_dir)
        return Counting()

    monkeypatch.setattr(finder_mod, "load_detector", fake_load)
    assert await privacy_sources.StorePrivacySources(_Store(False), tmp_path).detector("u") is None
    sources = privacy_sources.StorePrivacySources(_Store(True), tmp_path)
    assert await sources.detector("u") is None   # no files yet
    _pin(monkeypatch, FILES)
    _write(tmp_path, FILES)
    first = await sources.detector("u")
    assert first is not None and await sources.detector("u") is first
    assert loads == [tmp_path]


async def test_sources_try_again_only_when_the_files_change(tmp_path, monkeypatch):
    loads: list[Path] = []

    def failing_load(models_dir):
        loads.append(models_dir)
        return None

    monkeypatch.setattr(finder_mod, "load_detector", failing_load)
    _pin(monkeypatch, FILES)
    _write(tmp_path, FILES)
    sources = privacy_sources.StorePrivacySources(_Store(True), tmp_path)
    assert await sources.detector("u") is None and await sources.detector("u") is None
    assert len(loads) == 1
    (tmp_path / "tokenizer.json").write_bytes(b"{ }")
    assert await sources.detector("u") is None
    assert len(loads) == 2


async def test_sources_fake_mode_gives_the_fake_detector(tmp_path):
    sources = privacy_sources.StorePrivacySources(_Store(True), tmp_path, finder_mode="fake")
    assert isinstance(await sources.detector("u"), FakeDetector)
    off = privacy_sources.StorePrivacySources(_Store(False), tmp_path, finder_mode="fake")
    assert await off.detector("u") is None


async def test_sources_without_a_models_folder_have_no_detector():
    assert await privacy_sources.StorePrivacySources(_Store(True)).detector("u") is None


def test_name_detector_is_importable_from_both_places():
    assert privacy_sources.NameDetector is finder_mod.NameDetector


@pytest.mark.model
def test_gliner_onnx_on_fixture():
    folder = Path(os.environ.get("ROOST_NAME_FINDER_TEST_DIR", "")).expanduser()
    if not os.environ.get("ROOST_NAME_FINDER_TEST_DIR") or not model_files.files_verified(folder):
        pytest.skip("set ROOST_NAME_FINDER_TEST_DIR to a folder with the name model's files")
    detector = load_detector(folder)
    assert detector is not None
    texts = json.loads(FIXTURE.read_text(encoding="utf-8"))["texts"]
    marked = hit = 0
    times: list[float] = []
    for item in texts:
        began = time.perf_counter()
        people = [f for f in detector.find(item["text"]) if f.kind == "person"]
        times.append((time.perf_counter() - began) * 1000)
        for name in item["persons"]:
            start = item["text"].index(name)
            marked += 1
            hit += any(f.start < start + len(name) and start < f.end for f in people)
        assert not any(f.value in item["words"] for f in people), item["id"]
    assert hit / marked >= BENCH_PERSON_RECALL
    assert statistics.mean(times[1:]) <= BENCH_MS_MAX


def test_a_paragraph_whose_scoring_raised_is_scored_again_once_the_model_recovers(caplog):
    fake = FakeDetector({"Luis": "person"})
    broken = {"on": True}

    class Transient:
        def find(self, text):
            if broken["on"]:
                raise TimeoutError("busy")
            return fake.find(text)

    cached = CachedDetector(Transient(), b"k" * 32)
    assert cached.find("Then Luis") == ()
    broken["on"] = False
    assert [f.value for f in cached.find("Then Luis")] == ["Luis"]
    assert "TimeoutError" in caplog.text and "Luis" not in caplog.text


async def test_download_checks_files_off_the_event_loop(tmp_path, monkeypatch):
    import threading
    _pin(monkeypatch, FILES)
    _write(tmp_path, FILES)
    seen: list[int] = []
    real = model_files._file_ok

    def spying(path, size, sha256):
        seen.append(threading.get_ident())
        return real(path, size, sha256)

    monkeypatch.setattr(model_files, "_file_ok", spying)
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404))) as client:
        await model_files.download(tmp_path, client)   # every file is there: nothing fetched
    assert seen and threading.get_ident() not in seen


def test_model_finds_drop_a_web_address():
    """A web address is never a person or a street address (Gela's WhatsApp watcher, 2026-12-09)."""
    text = "Open https://web.whatsapp.com and ask Marta at Calle Mayor 12"
    found = (Found("address", 5, 29, "https://web.whatsapp.com"), Found("person", 38, 43, "Marta"),
             Found("address", 47, 61, "Calle Mayor 12"))
    guard = CommonWordGuard(Counting(found))
    assert [f.value for f in guard.find(text)] == ["Marta", "Calle Mayor 12"]
