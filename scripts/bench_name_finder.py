"""Benchmark a GLiNER ONNX name finder on the café fixture (private names, Task 5).

    uv run python scripts/bench_name_finder.py --model-dir <dir with model.onnx and tokenizer.json> \
        --labels person=person,address=address --thresholds 0.3,0.4,0.5

Prints, per threshold: person recall (a marked name overlapped by a found person), exact recall, false positives
(a found person that overlaps no marked name), common-word traps found, address recall and the mean ms per text.
``--guard`` applies Roost's common-word rule (``roost/privacy/finder.py``) as the gateway does."""

from __future__ import annotations

import argparse
import json
import statistics
import time
from dataclasses import dataclass
from pathlib import Path

from roost.privacy.detect import Found
from roost.privacy.gliner_onnx import GlinerOnnx, GlinerSettings

FIXTURE = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "privacy" / "cafe_texts.json"


@dataclass(frozen=True)
class Score:
    persons: int
    hit: int
    exact: int
    false_pos: int
    traps: int
    addresses: int
    address_hit: int
    ms: float


def _spans(text: str, values: list[str]) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    for value in values:
        start = text.index(value)
        spans.append((start, start + len(value), value))
    return spans


def _overlaps(found: Found, span: tuple[int, int, str]) -> bool:
    return found.start < span[1] and span[0] < found.end


def score(finder: object, texts: list[dict], show: bool) -> Score:
    totals = dict(persons=0, hit=0, exact=0, false_pos=0, traps=0, addresses=0, address_hit=0)
    times: list[float] = []
    for item in texts:
        text = item["text"]
        began = time.perf_counter()
        found = finder.find(text)  # type: ignore[attr-defined]
        times.append((time.perf_counter() - began) * 1000)
        people = [f for f in found if f.kind == "person"]
        places = [f for f in found if f.kind == "address"]
        marked = _spans(text, item["persons"])
        totals["persons"] += len(marked)
        totals["hit"] += sum(1 for span in marked if any(_overlaps(f, span) for f in people))
        totals["exact"] += sum(1 for span in marked if any(f.value == span[2] for f in people))
        wrong = [f for f in people if not any(_overlaps(f, span) for span in marked)]
        totals["false_pos"] += len(wrong)
        totals["traps"] += sum(1 for f in wrong if f.value.casefold() in {w.casefold() for w in item["words"]})
        streets = _spans(text, item["addresses"])
        totals["addresses"] += len(streets)
        totals["address_hit"] += sum(1 for span in streets if any(_overlaps(f, span) for f in places))
        if show:
            print(f"  {item['id']}: {[(f.kind, f.value) for f in found]}")
    return Score(**totals, ms=statistics.mean(times[1:]) if len(times) > 1 else times[0])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--model-file", default="model.onnx")
    parser.add_argument("--labels", default="person=person,address=address")
    parser.add_argument("--thresholds", default="0.3,0.4,0.5")
    parser.add_argument("--chunk-words", type=int, default=200)
    parser.add_argument("--guard", action="store_true")
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    labels = tuple(tuple(pair.split("=", 1)) for pair in args.labels.split(","))
    texts = json.loads(FIXTURE.read_text(encoding="utf-8"))["texts"]
    for threshold in (float(value) for value in args.thresholds.split(",")):
        settings = GlinerSettings(labels=labels, threshold=threshold, max_width=12,  # type: ignore[arg-type]
                                  chunk_words=args.chunk_words, max_tokens=512)
        finder: object = GlinerOnnx(args.model_dir / args.model_file, args.model_dir / "tokenizer.json", settings)
        if args.guard:
            from roost.privacy.finder import CommonWordGuard
            finder = CommonWordGuard(finder)  # type: ignore[arg-type]
        result = score(finder, texts, args.show)
        print(f"threshold {threshold}: person recall {result.hit}/{result.persons} "
              f"({100 * result.hit / result.persons:.1f}%), exact {result.exact}, false positives "
              f"{result.false_pos} (traps {result.traps}), addresses {result.address_hit}/{result.addresses}, "
              f"{result.ms:.1f} ms per text")


if __name__ == "__main__":
    main()
