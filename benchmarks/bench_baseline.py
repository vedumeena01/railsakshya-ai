"""What happens without an "unclear" outcome? The same recognition and extraction, forced to say right or wrong.

    python benchmarks/bench_baseline.py --sets final4 unseen     uses the recognition cache of bench_audio.py; writes results/baseline.json

The forced version believes the best transcript. A value it did not hear, or that differs, is a deviation.
It stands for a simple "transcribe, then match" system. It is our own construction, not somebody's product.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_engine.correlate import OPENERS
from ai_engine.metrics import wilson
from ai_engine.pipeline import EngineConfig, analyse_segments
from ai_engine.schema import Analysis, CheckResult
from benchmarks.bench_audio import EPOCH, FOLDER, RECOGNITION_CODE, with_gates
from benchmarks.harness import overall, packs
from datasets.scenarios import KINDS

OURS_ONLY = {"pn_distinct", "association"}  # checks that a simple matcher would not have


def forced(a: Analysis) -> bool:
    """Would a system without doubt call this a deviation?"""
    acts = {e.id: e.act for e in a.events}
    if not any(acts[i] in OPENERS for t in a.transactions for i in t.event_ids):
        return True  # no instruction found
    pack = {p.version: p for p in packs()}
    for t in a.transactions:
        rules = pack[t.rulepack_version].rules
        for f in t.findings:
            rule = rules.get(f.rule_id)
            if rule is None or rule.severity != "deviation" or rule.check in OURS_ONLY or f.result in (CheckResult.PASS, CheckResult.NOT_APPLICABLE):
                continue
            if rule.check == "interval" and t.interval_s is not None and rule.min_s is not None and rule.max_s is not None and rule.min_s <= t.interval_s <= rule.max_s:
                continue
            return True
    return False


def one(job: tuple[str, dict[str, Any], str]) -> tuple[str, str, float, bool, str] | None:
    name, e, code = job
    expected = KINDS[e["kind"]][1]
    if expected == "REVIEW_REQUIRED":
        return None  # these have no right answer that could be forced
    recs, segs, heard = [], [], {}
    for c in e["calls"]:
        i, s, h, _ = pickle.loads((FOLDER[name] / "recognition_cache" / f"{c['file'][:-4]}.{code}.pkl").read_bytes())  # our own output
        recs.append(i)
        segs += s
        heard |= h
    until = EPOCH + e["covered_until_s"]
    ours = overall(analyse_segments([x.model_copy(deep=True) for x in segs], recs, packs(), with_gates(e), heard, until))
    return name, expected, e["snr_db"], forced(analyse_segments(segs, recs, packs(), EngineConfig(use_alternatives=False), heard, until)), ours


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sets", nargs="+", choices=tuple(FOLDER), default=["final4", "unseen"])
    sets = ap.parse_args().sets
    code = hashlib.sha256(b"".join((ROOT / "ai_engine" / f).read_bytes() for f in RECOGNITION_CODE)).hexdigest()[:12]
    jobs = [(name, e, code) for name in sets for e in json.loads((FOLDER[name] / "audio_manifest.json").read_text("utf-8"))["scenarios"]]
    with ProcessPoolExecutor(6) as ex:
        rows = [r for r in ex.map(one, jobs, chunksize=4) if r]

    def table(rows: list[tuple[str, str, float, bool, str]]) -> dict[str, Any]:
        sound, faulty = [r for r in rows if r[1] == "COMPLIANT"], [r for r in rows if r[1] != "COMPLIANT"]
        accused = sum(r[3] for r in sound)
        return {"correct_calls_accused": f"{accused}/{len(sound)}", "accused_95ci": [round(x, 3) for x in wilson(accused, len(sound))], "faulty_calls_passed": f"{sum(not r[3] for r in faulty)}/{len(faulty)}",
                "with_a_third_outcome": {"correct_calls_accused": f"{sum(r[4] == 'POTENTIAL_DEVIATION' for r in sound)}/{len(sound)}", "correct_calls_settled": f"{sum(r[4] == 'COMPLIANT' for r in sound)}/{len(sound)}"}}  # fmt: skip

    out: dict[str, Any] = {"date": date.today().isoformat(), "sets": sets, "synthetic": True, "meaning": __doc__.strip().splitlines()[-2:], **table(rows),
                           "by_set": {n: table([r for r in rows if r[0] == n]) for n in sets}, "by_noise": {f"{q:g} dB": table([r for r in rows if r[2] == q]) for q in sorted({r[2] for r in rows})}}  # fmt: skip
    (ROOT / "benchmarks" / "results" / "baseline.json").write_text(json.dumps(out, indent=1) + "\n", "utf-8", newline="\n")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
