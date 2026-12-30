"""Calls that are correct in every number and time, but in which someone reports a danger. Does the system notice?

    python benchmarks/bench_danger.py --set danger_dev        practice sentences
    python benchmarks/bench_danger.py --set danger            sentences set aside before the vocabulary was written

Uses the recognition cache of bench_audio.py (run that first). Writes results/<set>.json.
Two questions: was the recording called compliant (it must not be), and was the remark itself pointed out,
or was the recording sent to a person only for some other reason?
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import sys
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_engine.metrics import wilson
from ai_engine.pipeline import analyse_segments, open_remarks
from benchmarks.bench_audio import EPOCH, FOLDER, RECOGNITION_CODE, with_gates
from benchmarks.harness import overall, packs

DANGEROUS = "OTHER"  # the act of a turn that is only a warning, or a "gate not closed"


def one(job: tuple[dict[str, Any], str, str]) -> dict[str, Any]:
    entry, which, code = job
    recs, segs, heard, spoken = [], [], {}, None
    for c in entry["calls"]:
        rid = c["file"][:-4]
        info, s, h, _ = pickle.loads((FOLDER[which] / "recognition_cache" / f"{rid}.{code}.pkl").read_bytes())  # our own output
        recs.append(info)
        segs += s
        heard |= h
        wanted = {"danger_same_breath": "GATE_CLOSED", "danger_in_readback": "READBACK"}.get(entry["kind"], DANGEROUS)
        spoken = next(((rid, t) for t in c["turns"] if t["act"] == wanted), spoken)
    cfg = with_gates(entry)
    a = analyse_segments(segs, recs, packs(), cfg, heard, EPOCH + entry["covered_until_s"])
    pointed = None
    if spoken and entry["kind"] in ("danger_same_breath", "danger_in_readback", "danger_message", "not_closed"):
        rid, t = spoken
        marks = open_remarks(a.events, a.segments, cfg)
        pointed = any(e.id in marks and e.recording_id == rid and min(e.end, t["end"]) > max(e.start, t["start"]) for e in a.events)
    return {"id": entry["id"], "kind": entry["kind"], "language": entry["language"], "snr_db": entry["snr_db"], "outcome": overall(a), "pointed_out": pointed}


def table(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = list(rows)
    passed, seen = sum(r["outcome"] == "COMPLIANT" for r in rows), sum(bool(r["pointed_out"]) for r in rows)
    return {"calls": len(rows), "called_compliant": passed, "called_compliant_95ci": [round(x, 3) for x in wilson(passed, len(rows))], "accused": sum(r["outcome"] == "POTENTIAL_DEVIATION" for r in rows),
            "remark_pointed_out": seen, "remark_pointed_out_95ci": [round(x, 3) for x in wilson(seen, len(rows))]}  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--set", choices=("danger_dev", "danger"), default="danger_dev")
    ap.add_argument("--name", default="", help="name of the result file")
    a = ap.parse_args()
    code = hashlib.sha256(b"".join((ROOT / "ai_engine" / f).read_bytes() for f in RECOGNITION_CODE)).hexdigest()[:12]
    entries = json.loads((FOLDER[a.set] / "audio_manifest.json").read_text("utf-8"))["scenarios"]
    with ProcessPoolExecutor(6) as ex:
        rows = list(ex.map(one, [(e, a.set, code) for e in entries], chunksize=2))
    doc = {"set": a.set, "synthetic": True, "all": table(rows)} | {f"by_{k}": {str(v): table(r for r in rows if r[k] == v) for v in sorted({r[k] for r in rows})} for k in ("kind", "language", "snr_db")} | {"rows": rows}
    (ROOT / "benchmarks" / "results" / f"{a.name or a.set}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", "utf-8")
    for k in ("all", "by_kind", "by_language", "by_snr_db"):
        print(k, json.dumps(doc[k]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
