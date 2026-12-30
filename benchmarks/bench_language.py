"""Automatic choice between Telugu and Hindi: the product's method against model confidence alone.

    python benchmarks/bench_language.py --set test --shard 0/3      then the other shards
    python benchmarks/bench_language.py --merge                     writes results/language.json

Turn boundaries come from the ground truth. English is not chosen automatically and is left out.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_engine import audio as audio_io
from ai_engine.asr.base import Transcript
from ai_engine.asr.indic_conformer import IndicConformerASR
from ai_engine.diarize import Turn
from ai_engine.metrics import wilson
from ai_engine.recordings import ASRConfig, detect_language

RESULTS, CALLS = ROOT / "benchmarks" / "results", 45


class Listener:
    """Passes work to the recogniser and keeps the answers, so that both methods judge the same transcripts."""

    def __init__(self, asr: IndicConformerASR) -> None:
        self.asr, self.said = asr, {"te": [], "hi": []}

    def transcribe(self, x: np.ndarray, language: str) -> Transcript:
        t = self.asr.transcribe(x[: 6 * 16000], language)
        self.said[language].append(t.confidence or 0.0)
        return t


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--set", choices=("dev", "test"), default="test")
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--merge", action="store_true")
    a = ap.parse_args()
    if a.merge:
        doc: dict = {"synthetic": True, "sets": {}}
        for which in ("dev", "test"):
            parts = sorted(RESULTS.glob(f"language_part_{which}_*.json"))
            rows = [r for p in parts for r in json.loads(p.read_text("utf-8"))]
            if rows:
                doc["sets"][which] = {m: {"right": sum(r[m] == r["language"] for r in rows), "of": len(rows), "interval_95": [round(v, 3) for v in wilson(sum(r[m] == r["language"] for r in rows), len(rows))]} for m in ("product", "confidence_only")}
                doc["sets"][which]["used_for_tuning"] = which == "dev"
            for p in parts:
                p.unlink()
        (RESULTS / "language.json").write_text(json.dumps(doc, indent=1) + "\n", "utf-8")
        print(json.dumps(doc["sets"], indent=1))
        return 0
    folder = ROOT / "datasets" / "generated" / {"dev": "audio", "test": "audio_test"}[a.set]
    i, n = map(int, a.shard.split("/"))
    calls = [(e["language"], c) for e in json.loads((folder / "audio_manifest.json").read_text("utf-8"))["scenarios"] if e["language"] != "en" for c in e["calls"]]
    asr, rows = IndicConformerASR(3), []
    for language, c in calls[:: max(1, len(calls) // CALLS)][:CALLS][i::n]:
        listener = Listener(asr)
        turns = [Turn(t["start"], t["end"], t["role"]) for t in c["turns"] if t["clear"]]
        got = detect_language(audio_io.load(folder / c["file"]), turns, ASRConfig(primary=listener))
        rows.append({"file": c["file"], "language": language, "product": got, "confidence_only": max(("te", "hi"), key=lambda k: np.mean(listener.said[k]))})
        (RESULTS / f"language_part_{a.set}_{i}.json").write_text(json.dumps(rows), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
