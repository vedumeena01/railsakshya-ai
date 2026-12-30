"""How long one recording takes, with the settings of the product: one process, one recording at a time.

    python benchmarks/bench_latency.py       writes results/latency.json (about two minutes; close other programs first)
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from datetime import date
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_engine.asr.baselines import english_asr
from ai_engine.asr.indic_conformer import IndicConformerASR
from ai_engine.pipeline import analyse_segments
from ai_engine.recordings import ASRConfig, transcribe_recording
from ai_engine.rules import load_packs
from ai_engine.schema import RecordingInfo


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    me, files = psutil.Process(), sorted((ROOT / "samples").glob("*.wav"))
    busy = psutil.cpu_percent(interval=2)
    asr = IndicConformerASR(4)
    cfg, packs = ASRConfig(primary=asr, aligner=asr, fallback={"en": english_asr(4)}), load_packs(ROOT / "config" / "rulepacks")
    rows = []
    for f in files:
        cpu, t0 = me.cpu_times(), time.perf_counter()
        info, segments, heard = transcribe_recording(f, RecordingInfo(id=f.stem, sha256="", filename=f.name, started_at=1_798_600_000.0, synthetic=True), cfg, "auto")
        t1 = time.perf_counter()
        analyse_segments(segments, [info], packs, heard=heard)
        t2, now = time.perf_counter(), me.cpu_times()
        assert info.quality
        rows.append({"file": f.name, "audio_s": round(info.quality.duration_s, 1), "recognition_s": round(t1 - t0, 2), "judging_s": round(t2 - t1, 2), "cores_used": round((now.user + now.system - cpu.user - cpu.system) / (t2 - t0), 1)})
        print(rows[-1])
    # The first recording also loads the models, so it is reported on its own.
    first, rest = rows[0], rows[1:]
    wall, audio = sum(r["recognition_s"] + r["judging_s"] for r in rest), sum(r["audio_s"] for r in rest)
    out = {
        "date": date.today().isoformat(), "machine": {"cpu": platform.processor(), "cores": psutil.cpu_count(logical=False), "ram_gb": round(psutil.virtual_memory().total / 2**30, 1), "gpu": "none used"},
        "other_load_percent": busy, "synthetic": True, "recordings": len(rest), "audio_s": round(audio, 1),
        "real_time_factor": round(wall / audio, 3), "seconds_per_recording_median": round(statistics.median(r["recognition_s"] + r["judging_s"] for r in rest), 2),
        "seconds_per_recording_max": round(max(r["recognition_s"] + r["judging_s"] for r in rest), 2), "judging_share": round(sum(r["judging_s"] for r in rest) / wall, 3),
        "cores_used_mean": round(statistics.mean(r["cores_used"] for r in rest), 1), "peak_memory_mb": round(me.memory_info().peak_wset / 2**20) if hasattr(me.memory_info(), "peak_wset") else round(me.memory_info().rss / 2**20),
        "first_recording_with_model_loading_s": round(first["recognition_s"] + first["judging_s"], 1), "rows": rows,
    }  # fmt: skip
    (ROOT / "benchmarks" / "results" / "latency.json").write_text(json.dumps(out, indent=1) + "\n", "utf-8", newline="\n")
    print({k: v for k, v in out.items() if k != "rows"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
