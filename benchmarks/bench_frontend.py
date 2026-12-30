"""Does noise filtering help? Measured separately for detecting speech and for recognising it.

    python benchmarks/bench_frontend.py --part detection
    python benchmarks/bench_frontend.py --part recognition --language te

Dev-phrase audio only. Recognition uses the true turn boundaries, so it isolates the recogniser.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_engine import audio, diarize, metrics
from ai_engine.asr.base import SAMPLE_RATE
from ai_engine.asr.indic_conformer import IndicConformerASR
from ai_engine.extract import normalise

AUDIO = ROOT / "datasets" / "generated" / "audio"
FILTERS = {"unfiltered": lambda x: x, "filtered": audio.denoise}


def detection(entries: list[dict[str, Any]]) -> dict[str, Any]:
    found: dict[str, list[float]] = defaultdict(lambda: [0, 0, 0])
    for m in entries:
        for c in m["calls"]:
            a = audio.load(AUDIO / c["file"])
            truth = np.zeros(a.samples.shape[1] // 160 + 1, bool)
            for t in c["turns"]:
                if t["clear"]:
                    truth[int(t["start"] * 100) : int(t["end"] * 100)] = True
            for name, f in FILTERS.items():
                heard = np.zeros_like(truth)
                for ch in a.samples:
                    for s, e in diarize.speech_regions(f(ch)):
                        heard[int(s * 100) : int(e * 100)] = True
                r = found[f"{name} @ {m['snr_db']:.0f} dB"]
                r[0], r[1], r[2] = r[0] + (truth & heard).sum() / 100, r[1] + truth.sum() / 100, r[2] + (heard & ~truth).sum() / 100
    return {k: {"speech_found": round(a / b, 3), "false_seconds": round(c, 1), "speech_seconds": round(b, 1)} for k, (a, b, c) in sorted(found.items())}


def recognition(entries: list[dict[str, Any]], language: str) -> dict[str, Any]:
    asr, err = IndicConformerASR(3), defaultdict(lambda: [0, 0])
    for m in entries:
        c = m["calls"][0]
        a = audio.load(AUDIO / c["file"])
        for t in [t for t in c["turns"] if t["clear"]][:2]:
            x = a.mono if len(a.samples) == 1 else a.samples[0 if t["role"] == "SM" else 1]
            truth = normalise(t["text"]).replace(" ", "")
            for name, f in FILTERS.items():
                clip = f(x)[max(0, int((t["start"] - 0.15) * SAMPLE_RATE)) : int((t["end"] + 0.15) * SAMPLE_RATE)]
                got = normalise(asr.transcribe(clip, language).text).replace(" ", "")
                r = err[f"{name} @ {m['snr_db']:.0f} dB"]
                r[0], r[1] = r[0] + metrics.edit_distance(list(truth), list(got)), r[1] + len(truth)
    return {k: {"cer": round(a / b, 3), "characters": b} for k, (a, b) in sorted(err.items())}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--part", choices=("detection", "recognition"), required=True)
    ap.add_argument("--language", default="te")
    args = ap.parse_args()
    entries = json.loads((AUDIO / "audio_manifest.json").read_text("utf-8"))["scenarios"]
    if args.part == "detection":
        name, result = "frontend_detection", detection(entries[::2])
    else:
        mine = [m for m in entries if m["language"] == args.language]
        name, result = f"frontend_recognition_{args.language}", recognition(mine[:15], args.language)
    out = ROOT / "benchmarks" / "results" / f"{name}.json"
    out.write_text(json.dumps(result, indent=1), "utf-8")
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
