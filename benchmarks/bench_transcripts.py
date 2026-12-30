"""Judgement engine alone, on scenario text: how often is the outcome right, and which way does it err?

    python benchmarks/bench_transcripts.py            about a minute; writes results/transcripts.json

The scenarios come from a seed that was not used for tuning. This says nothing about speech recognition.
"dev" and "held" wording is known to the grammar; "fresh" wording was set aside before the grammar was widened.
"""
from __future__ import annotations

import datetime as dt
import json
import platform
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_engine import __version__
from ai_engine.metrics import wilson
from benchmarks.harness import run_many
from datasets.scenarios import generate

SEED, N = 5300, 600
CONDITIONS: dict[str, tuple[str, dict[str, Any]]] = {
    "clean text": ("dev", {}),
    "clean text, no word times (as BHASHINI documents)": ("dev", {"word_times": False}),
    "6% of digits misheard, one transcript": ("dev", {"error_rate": 0.06}),
    "6% of digits misheard, two recognisers": ("dev", {"error_rate": 0.06, "second": True}),
    "the second set of known wording": ("held", {}),
    "wording never seen by the grammar": ("fresh", {}),
}


def share(hits: int, n: int) -> dict[str, Any]:
    lo, hi = wilson(hits, n)
    return {"count": hits, "of": n, "share": round(hits / n, 3) if n else None, "interval_95": [round(lo, 3), round(hi, 3)]}


def table(rows: list[dict[str, Any]]) -> dict[str, Any]:
    settled = [r for r in rows if r["got"] != "REVIEW_REQUIRED"]
    good = [r for r in rows if r["expected"] != "POTENTIAL_DEVIATION"]
    faulty = [r for r in rows if r["expected"] == "POTENTIAL_DEVIATION"]
    return {
        "outcome_right": share(sum(r["got"] == r["expected"] for r in rows), len(rows)), "settled_without_a_person": share(len(settled), len(rows)),
        "settled_correctly": share(sum(r["got"] == r["expected"] for r in settled), len(settled)), "false_accusations": share(sum(r["got"] == "POTENTIAL_DEVIATION" for r in good), len(good)),
        "deviations_called_compliant": share(sum(r["got"] == "COMPLIANT" for r in faulty), len(faulty)), "scenario_type_right": share(sum(r["scenario_ok"] for r in rows), len(rows)),
        "wrong_kinds": dict(Counter(r["kind"] for r in settled if r["got"] != r["expected"])),
    }  # fmt: skip


def main() -> int:
    t0 = time.time()
    everything = generate(4 * N, SEED, 0.4)
    sets = {split: [s for s in everything if s.split == split][:N] for split in ("dev", "held")}
    sets["fresh"] = generate(N, SEED, wording="fresh")
    result = {
        "date": dt.date.today().isoformat(), "engine": __version__, "seed": SEED, "synthetic": True, "machine": platform.processor(),
        "note": "'dev' and 'held' wording was visible while the grammar was written; 'fresh' wording was not. Digit errors are simulated.",
        "conditions": {name: table(run_many(sets[split], **opt)) for name, (split, opt) in CONDITIONS.items()},
    }  # fmt: skip
    out = ROOT / "benchmarks" / "results" / "transcripts.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", "utf-8")
    for name, t in result["conditions"].items():
        print(f"{name:<52}", *(f"{k}={v['count']}/{v['of']}" for k, v in t.items() if k != "wrong_kinds"), t["wrong_kinds"])
    print(f"{time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
