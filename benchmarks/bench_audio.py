"""End-to-end benchmark on synthetic telephone audio with real speech recognition.

    python benchmarks/bench_audio.py --set dev --shard 0/3     (one process per shard, in parallel)
    python benchmarks/bench_audio.py --set dev --merge

Recognition output is cached beside the audio, so rules can be re-measured in seconds.

Measures recognition, diarization, role assignment, field accuracy, timing error and the final
outcome, and compares three decision policies on the SAME transcripts:
  single    trust the one best transcript (what a simple pipeline would do)
  readings  test the rules on every plausible reading (this project)
  gates     the same, told which 10 gates the station has (as a real installation would be)
Results describe synthetic speech over a simulated line. They are not railway accuracy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import random
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import psutil

from ai_engine import metrics
from ai_engine.asr.baselines import english_asr
from ai_engine.asr.indic_conformer import IndicConformerASR
from ai_engine.extract import Formats
from ai_engine.pipeline import EngineConfig, analyse_segments
from ai_engine.recordings import ASRConfig, transcribe_recording
from ai_engine.schema import Analysis, RecordingInfo
from benchmarks.harness import overall, packs
from datasets.scenarios import KINDS

EPOCH = 1_798_000_000.0
GENERATED = ROOT / "datasets" / "generated"
FOLDER = {"dev": GENERATED / "audio", "test": GENERATED / "audio_test", "final": GENERATED / "audio_final", "final2": GENERATED / "audio_final2", "final3": GENERATED / "audio_final3"}
RECOGNITION_CODE = ("audio.py", "diarize.py", "recordings.py", "asr/indic_conformer.py", "asr/baselines.py")


def review_seconds(a: Analysis) -> float:
    """Audio a reviewer must hear: the question clip, or the evidence when there is no question."""
    clips: set[tuple[str, float, float]] = set()
    for t in a.transactions:
        for f in t.findings:
            if t.outcome.value != "COMPLIANT" and f.result.value not in ("PASS", "NOT_APPLICABLE"):
                if f.question:
                    clips.add((f.question.recording_id, f.question.start, f.question.end))
                else:
                    clips.update((e.recording_id, e.start, e.end) for e in f.evidence)
    clips |= {(e.recording_id, e.start, e.end) for e in a.events if e.id in a.unlinked_event_ids and e.act.value == "OTHER"}
    total = 0.0
    for rec in {c[0] for c in clips}:
        end = -1.0
        for _, s, e in sorted(c for c in clips if c[0] == rec):
            total += max(0.0, e - max(s, end))
            end = max(end, e)
    return total


def score_fields(entry: dict[str, Any], a: Analysis, bump: Any) -> None:
    """Match each spoken field with what was extracted from the overlapping segment."""
    for c in entry["calls"]:
        rid = c["file"][:-4]
        for turn in c["turns"]:
            if not turn["clear"]:
                continue
            hits = [e for e in a.events if e.recording_id == rid and min(e.end, turn["end"]) - max(e.start, turn["start"]) > 0.5 * (turn["end"] - turn["start"])]
            bump("act", bool([e for e in hits if e.act.value == turn["act"]]), bool([e for e in hits if e.act.value != "OTHER"]))
            role = {"SM": "STATION_MASTER", "GK": "GATE_KEEPER"}[turn["role"]]
            bump("role", any(e.role.value == role for e in hits), any(e.role.value != "UNKNOWN" for e in hits))
            for name, value in turn["truth"].items():
                slots = [e.slots[name] for e in hits if name in e.slots]
                bump(name, any(s.best == value for s in slots), any(s.well_formed for s in slots))
                bump(name + "_among_readings", any(value in s.values for s in slots), any(s.well_formed for s in slots))


def merge(out: Path, which: str) -> int:
    shards = [json.loads(p.read_text("utf-8")) for p in sorted(out.glob(f"audio_{which}_shard_*.json"))]
    rows = sorted((r for s in shards for r in s["rows"]), key=lambda r: r["id"])
    n = len(rows)
    fields: dict[str, list[int]] = {}
    for s in shards:
        for k, v in s["fields"].items():
            fields[k] = [a + b for a, b in zip(fields.get(k, [0, 0, 0]), v, strict=True)]
    pn = sorted(abs(x) for s in shards for x in s["pn_start_error_s"])
    der = [x for s in shards for x in s["der"]]

    def table(items: list[dict[str, Any]], policy: str) -> dict[str, Any]:
        settled = [r for r in items if r[policy] in ("COMPLIANT", "POTENTIAL_DEVIATION")]
        sound = [r for r in items if r["expected"] != "POTENTIAL_DEVIATION"]
        faulty = [r for r in items if r["expected"] == "POTENTIAL_DEVIATION"]
        accused, missed = sum(r[policy] == "POTENTIAL_DEVIATION" for r in sound), sum(r[policy] == "COMPLIANT" for r in faulty)
        return {
            "scenarios": len(items), "exact": sum(r[policy] == r["expected"] for r in items), "settled_automatically": len(settled),
            "settled_correctly": sum(r[policy] == r["expected"] for r in settled), "sent_to_review": len(items) - len(settled),
            "false_accusations": f"{accused}/{len(sound)}", "false_accusation_95ci": [round(x, 3) for x in metrics.wilson(accused, len(sound))] if sound else None,
            "missed_deviations_called_compliant": f"{missed}/{len(faulty)}", "missed_95ci": [round(x, 3) for x in metrics.wilson(missed, len(faulty))] if faulty else None,
        }  # fmt: skip

    audio_s, busy = sum(s["audio_s"] for s in shards), sum(s["busy_s"] for s in shards)
    report = {
        "set": which, "synthetic": True, "n": n,
        "outcomes": {p: table(rows, p) for p in ("single", "readings", "gates")},
        "by_snr_db": {str(q): table([r for r in rows if r["snr_db"] == q], "gates") for q in sorted({r["snr_db"] for r in rows})},
        "by_language": {q: table([r for r in rows if r["language"] == q], "gates") for q in sorted({r["language"] for r in rows})},
        "fields": {k: {"spoken": t, "given": g, "right": r, "precision": round(r / g, 3) if g else None, "recall": round(r / t, 3) if t else None} for k, (r, g, t) in fields.items()},
        "pn_start_error_s": {"n": len(pn), "median": pn[len(pn) // 2], "p95": pn[int(len(pn) * 0.95)], "max": pn[-1]} if pn else None,
        "diarization_error_mean": round(sum(der) / len(der), 3), "scenario_identified": sum(r["scenario_ok"] for r in rows),
        "review_audio_share": round(sum(r["review_s"] for r in rows) / sum(r["audio_s"] for r in rows), 3),
        "real_time_factor": round(busy / audio_s, 3), "threads_per_process": shards[0]["threads"], "peak_rss_mb": max((s["peak_rss_mb"] or 0 for s in shards), default=0) or None,
        "rows": rows,
    }  # fmt: skip
    (out / f"audio_{which}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1))
    return 0


def with_gates(entry: dict[str, Any]) -> EngineConfig:
    """Ten gates: those spoken in the scenario plus others drawn at random."""
    gates = {t["truth"]["gate"] for c in entry["calls"] for t in c["turns"] if "gate" in t["truth"]}
    rng = random.Random(entry["seed"])
    while len(gates) < 10:
        gates.add(str(rng.randrange(10, 100)))
    cfg = EngineConfig()
    cfg.extract.formats = Formats(known_gates=frozenset(gates))
    return cfg


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--set", choices=tuple(FOLDER), default="dev")
    ap.add_argument("--merge", action="store_true", help="combine finished shards into one result file")
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--threads", type=int, default=3)
    ap.add_argument("--out", type=Path, default=ROOT / "benchmarks" / "results")
    args = ap.parse_args()
    i, n = map(int, args.shard.split("/"))
    folder = FOLDER[args.set]
    if args.merge:
        return merge(args.out, args.set)
    entries = json.loads((folder / "audio_manifest.json").read_text("utf-8"))["scenarios"]
    entries = (entries[: args.limit] if args.limit else entries)[i::n]
    code = hashlib.sha256(b"".join((ROOT / "ai_engine" / f).read_bytes() for f in RECOGNITION_CODE)).hexdigest()[:12]
    cache = folder / "recognition_cache"
    cache.mkdir(exist_ok=True)
    asr = IndicConformerASR(args.threads)
    cfg = ASRConfig(primary=asr, aligner=asr, fallback={"en": english_asr(args.threads)})
    fields: dict[str, list[int]] = {}
    rows, heard_s, busy_s, pn_err, der, fresh = [], 0.0, 0.0, [], [], 0
    for m in entries:
        recs, segs, heard = [], [], {}
        for c in m["calls"]:
            info = RecordingInfo(id=c["file"][:-4], sha256="", filename=c["file"], started_at=EPOCH + c["offset_s"], clock_uncertainty_s=1.0, synthetic=True)
            kept = cache / f"{info.id}.{code}.pkl"  # our own output, never a downloaded pickle
            if kept.exists():
                info, s, h, took = pickle.loads(kept.read_bytes())
            else:
                t0 = time.perf_counter()
                info, s, h = transcribe_recording(folder / c["file"], info, cfg, m["language"])
                took, fresh = time.perf_counter() - t0, fresh + 1
                kept.write_bytes(pickle.dumps((info, s, h, took)))
            busy_s += took
            recs.append(info)
            segs += s
            heard |= h
            heard_s += info.quality.duration_s if info.quality else 0
            der.append(metrics.diarization_error([(t["start"], t["end"], t["role"]) for t in c["turns"] if t["clear"]], [(x.start + 0.15, x.end - 0.15, x.speaker) for x in s]))
        t0 = time.perf_counter()
        policies = {}
        for name, cfg_e in (("readings", EngineConfig()), ("single", EngineConfig(use_alternatives=False)), ("gates", with_gates(m))):
            policies[name] = analyse_segments([x.model_copy(deep=True) for x in segs], recs, packs(), cfg_e, heard, EPOCH + m["covered_until_s"])
        busy_s += time.perf_counter() - t0
        a = policies["gates"]

        def bump(key: str, right: bool, given: bool) -> None:
            f = fields.setdefault(key, [0, 0, 0])
            f[0] += right
            f[1] += given
            f[2] += 1

        score_fields(m, a, bump)
        for c in m["calls"]:
            for turn in c["turns"]:
                if turn["pn_start"] is not None and turn["clear"]:
                    near = [e.slots["pn"] for e in a.events if e.recording_id == c["file"][:-4] and "pn" in e.slots and e.start < turn["pn_start"] < e.end]
                    pn_err += [round(s.start - turn["pn_start"], 3) for s in near[:1]]
        rows.append({
            "id": m["id"], "kind": m["kind"], "language": m["language"], "snr_db": m["snr_db"], "stereo": m["stereo"], "expected": KINDS[m["kind"]][1],
            **{name: overall(x) for name, x in policies.items()},
            "scenario_ok": [t["scenario"] for t in m["transactions"]] == [t.scenario for t in a.transactions],
            "review_s": round(review_seconds(a), 1) if overall(a) != "COMPLIANT" else 0.0, "audio_s": round(sum(r.quality.duration_s for r in recs if r.quality), 1),
        })  # fmt: skip
    args.out.mkdir(parents=True, exist_ok=True)
    result = {"shard": args.shard, "rows": rows, "fields": fields, "pn_start_error_s": pn_err, "der": der, "audio_s": heard_s, "busy_s": busy_s,
              "threads": args.threads, "peak_rss_mb": round(psutil.Process().memory_info().peak_wset / 1e6) if fresh and hasattr(psutil.Process().memory_info(), "peak_wset") else None}  # fmt: skip
    (args.out / f"audio_{args.set}_shard_{i}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")
    ok = sum(r["readings"] == r["expected"] for r in rows)
    print(f"shard {args.shard}: {len(rows)} scenarios, {heard_s:.0f} s audio in {busy_s:.0f} s, exact outcome {ok}/{len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
