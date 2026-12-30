"""What happens without an "unclear" outcome? The same recognition and extraction, forced to say right or wrong.

    python benchmarks/bench_baseline.py      uses the recognition cache of bench_audio.py; writes results/baseline.json

The forced version believes the best transcript. A value it did not hear, or that differs, is a deviation.
It stands for a simple "transcribe, then match" system. It is our own construction, not somebody's product.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import sys
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_engine.correlate import OPENERS
from ai_engine.metrics import wilson
from ai_engine.pipeline import EngineConfig, analyse_segments
from ai_engine.schema import Analysis, CheckResult
from benchmarks.bench_audio import EPOCH, FOLDER, RECOGNITION_CODE
from benchmarks.harness import packs
from datasets.scenarios import KINDS

FRESH = ("final", "final2", "final3")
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


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    code = hashlib.sha256(b"".join((ROOT / "ai_engine" / f).read_bytes() for f in RECOGNITION_CODE)).hexdigest()[:12]
    count: dict[str, list[int]] = {}
    for name in FRESH:
        for e in json.loads((FOLDER[name] / "audio_manifest.json").read_text("utf-8"))["scenarios"]:
            expected = KINDS[e["kind"]][1]
            if expected == "REVIEW_REQUIRED":
                continue  # these have no right answer that could be forced
            recs, segs, heard = [], [], {}
            for c in e["calls"]:
                i, s, h, _ = pickle.loads((FOLDER[name] / "recognition_cache" / f"{c['file'][:-4]}.{code}.pkl").read_bytes())
                recs.append(i)
                segs += s
                heard |= h
            a = analyse_segments(segs, recs, packs(), EngineConfig(use_alternatives=False), heard, EPOCH + e["covered_until_s"])
            for key in (f"{expected} all", f"{expected} {e['snr_db']:g} dB"):
                n = count.setdefault(key, [0, 0])
                n[0] += forced(a)
                n[1] += 1
    accused, sound = count["COMPLIANT all"]
    caught, faulty = count["POTENTIAL_DEVIATION all"]
    out: dict[str, Any] = {
        "date": date.today().isoformat(), "sets": list(FRESH), "synthetic": True, "meaning": __doc__.strip().splitlines()[-2:],
        "correct_calls_accused": f"{accused}/{sound}", "accused_95ci": [round(x, 3) for x in wilson(accused, sound)], "faulty_calls_passed": f"{faulty - caught}/{faulty}",
        "accused_by_noise": {k.split(" ", 1)[1]: f"{a}/{b}" for k, (a, b) in sorted(count.items()) if k.startswith("COMPLIANT") and "dB" in k},
    }  # fmt: skip
    (ROOT / "benchmarks" / "results" / "baseline.json").write_text(json.dumps(out, indent=1) + "\n", "utf-8", newline="\n")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
