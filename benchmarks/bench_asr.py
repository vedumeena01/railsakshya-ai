"""Compare speech recognisers on the unseen test audio, one spoken turn at a time.

    python benchmarks/bench_asr.py --provider indic-conformer --language te      one combination
    python benchmarks/bench_asr.py --merge                                       writes results/asr.json

Turn boundaries come from the ground truth, so this measures recognition only. "numbers" is the share
of spoken gate, train and private numbers that can be read back exactly from the transcript.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ai_engine import audio as audio_io
from ai_engine import metrics
from ai_engine.asr.base import SAMPLE_RATE
from ai_engine.asr.baselines import VoskASR, WhisperASR
from ai_engine.asr.indic_conformer import IndicConformerASR
from ai_engine.extract import normalise
from ai_engine.numbers import find_numbers

AUDIO, RESULTS = ROOT / "datasets" / "generated" / "audio_test", ROOT / "benchmarks" / "results"
PROVIDERS = {"indic-conformer": IndicConformerASR, "vosk": lambda n: VoskASR(), "whisper-small": WhisperASR}
TURNS, THREADS = 30, 3


def turns(language: str) -> list[tuple[Path, float, dict]]:
    """The same turns for every provider, spread evenly over scenarios and noise levels."""
    entries = json.loads((AUDIO / "audio_manifest.json").read_text("utf-8"))["scenarios"]
    every = [(AUDIO / c["file"], e["snr_db"], t) for e in entries if e["language"] == language for c in e["calls"] for t in c["turns"] if t["clear"]]
    step = max(1, len(every) // TURNS)
    return every[::step][:TURNS]


def run(provider: str, language: str) -> dict:
    asr = PROVIDERS[provider](THREADS)
    chosen, loaded = turns(language), {}
    totals: dict[str, list[float]] = {}
    asr.transcribe(audio_io.load(chosen[0][0]).mono[:SAMPLE_RATE], language)  # load the model outside the timing
    spent = seconds = 0.0
    for path, snr, t in chosen:
        x = loaded.setdefault(path, audio_io.load(path).mono)[int((t["start"] - 0.15) * SAMPLE_RATE) : int((t["end"] + 0.15) * SAMPLE_RATE)]
        t0 = time.perf_counter()
        got = asr.transcribe(x, language).text
        spent, seconds = spent + time.perf_counter() - t0, seconds + len(x) / SAMPLE_RATE
        truth, heard = normalise(t["text"]).split(), normalise(got).split()
        readings = {r for s in find_numbers(heard) for r in s.readings}
        joined = "".join(s.readings[0] for s in find_numbers(heard))
        numbers = [v for k, v in t["truth"].items() if k in ("gate", "train", "pn")]
        for key in ("all", f"{snr:.0f} dB"):
            r = totals.setdefault(key, [0, 0, 0, 0, 0, 0])
            a, b = "".join(truth), "".join(heard)
            for i, v in enumerate((metrics.edit_distance(truth, heard), len(truth), metrics.edit_distance(list(a), list(b)), len(a), sum(n in readings or n in joined for n in numbers), len(numbers))):
                r[i] += v
    return {"provider": provider, "model": asr.model, "language": language, "turns": len(chosen), "real_time_factor": round(spent / seconds, 3), "threads": THREADS,
            "by_noise": {k: {"wer": round(a / b, 3), "cer": round(c / d, 3), "numbers": f"{int(e)}/{int(f)}"} for k, (a, b, c, d, e, f) in totals.items()}}  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--provider", choices=PROVIDERS)
    ap.add_argument("--language", choices=("te", "hi", "en"))
    ap.add_argument("--merge", action="store_true")
    a = ap.parse_args()
    if a.merge:
        parts = sorted(RESULTS.glob("asr_part_*.json"))
        old = json.loads((RESULTS / "asr.json").read_text("utf-8"))["results"] if (RESULTS / "asr.json").exists() else []
        kept = {(r["provider"], r["language"]): r for r in [*old, *(json.loads(p.read_text("utf-8")) for p in parts)]}  # a new run replaces the same pair only
        doc = {"date": dt.date.today().isoformat(), "machine": platform.processor(), "synthetic": True, "audio": "unseen synthetic test set (seed 4100), telephone band, SNR 30/20/12/6 dB",
               "note": "Synthetic voices are easier than real calls. BHASHINI was not measured: no credentials.", "results": [kept[k] for k in sorted(kept)]}  # fmt: skip
        (RESULTS / "asr.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", "utf-8")
        for p in parts:
            p.unlink()
        for r in doc["results"]:
            print(f"{r['provider']:<16} {r['language']} n={r['turns']} RTF {r['real_time_factor']:<6}", {k: tuple(v.values()) for k, v in r["by_noise"].items()})
        return 0
    result = run(a.provider, a.language)
    (RESULTS / f"asr_part_{a.provider}_{a.language}.json").write_text(json.dumps(result, ensure_ascii=False), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
