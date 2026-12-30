"""Random correct and faulty calls with misheard numbers, judged by the machine and then by truthful answers.

    python benchmarks/bench_stress.py --cases 4000 --seed 9100

Transcript level: number words are swapped for others at a random rate of 2 to 50 percent. The simulated
reviewer types what is really said in each passage the system asks about, until the case is settled.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_engine.metrics import wilson
from ai_engine.pipeline import Correction, EngineConfig, analyse_segments, evaluate_events, overall
from ai_engine.rules import RulePack, load_packs
from datasets.scenarios import KINDS, build
from datasets.to_segments import to_segments, word_times

CFG, PACKS = EngineConfig(), list[RulePack]()
DECIDED = sorted(k for k, v in KINDS.items() if v[1] != "REVIEW_REQUIRED")


def one(seed: int) -> dict[str, Any]:
    PACKS or PACKS.extend(load_packs(ROOT / "config" / "rulepacks"))
    rng = random.Random(seed)
    kind, language, rate = rng.choice(DECIDED), rng.choice(["te", "hi", "en"]), rng.uniform(0.02, 0.5)
    s = build(kind, seed, language, "dev", "X")
    said = {x.id: x.text for x in to_segments(s)[0]}
    segments, infos, until = to_segments(s, error_rate=rate, seed=seed)
    a = analyse_segments(segments, infos, PACKS, CFG, word_times(segments), covered_until=until)
    fixes: list[Correction] = []
    first = verdict = ""
    while True:
        found, loose = evaluate_events(a.events, a.segments, a.recordings, PACKS, CFG, until, fixes)
        verdict = overall(found, loose).value
        first = first or verdict
        questions = [f.question for t in found for f in t.findings if f.question and f.result.value not in ("PASS", "NOT_APPLICABLE")]
        left = [i for q in questions if (i := (q.event_id or "").rpartition(".e")[0]) and i not in {c.target_id for c in fixes}]
        if verdict != "REVIEW_REQUIRED" or not left:
            return {"seed": seed, "kind": kind, "language": language, "expected": s.expected_outcome, "machine": first, "after_answers": verdict, "answers": len(fixes)}
        fixes.append(Correction(target_id=left[0], field="text", value=said[left[0]] or "-"))


def table(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    sound, faulty = [r for r in rows if r["expected"] == "COMPLIANT"], [r for r in rows if r["expected"] != "COMPLIANT"]
    accused, missed = sum(r[key] == "POTENTIAL_DEVIATION" for r in sound), sum(r[key] == "COMPLIANT" for r in faulty)
    return {"settled": sum(r[key] != "REVIEW_REQUIRED" for r in rows), "right": sum(r[key] == r["expected"] for r in rows),
            "correct_calls": len(sound), "false_accusations": accused, "false_accusation_95ci": [round(x, 5) for x in wilson(accused, len(sound))],
            "faulty_calls": len(faulty), "missed": missed, "missed_95ci": [round(x, 5) for x in wilson(missed, len(faulty))],
            "missed_kinds": dict(Counter(r["kind"] for r in faulty if r[key] == "COMPLIANT"))}  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cases", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=9100)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    with ProcessPoolExecutor(a.workers) as ex:
        rows = list(ex.map(one, range(a.seed * 10_000, a.seed * 10_000 + a.cases), chunksize=50))
    doc = {"cases": len(rows), "seed": a.seed, "synthetic": True, "level": "transcripts, one recogniser, 2 to 50 percent of number words swapped",
           "machine": table(rows, "machine"), "after_truthful_answers": table(rows, "after_answers"),
           "wrong_after_answers": [r for r in rows if r["after_answers"] not in (r["expected"], "REVIEW_REQUIRED")]}  # fmt: skip
    (ROOT / "benchmarks" / "results" / "stress.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(json.dumps({k: v for k, v in doc.items() if k != "wrong_after_answers"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
