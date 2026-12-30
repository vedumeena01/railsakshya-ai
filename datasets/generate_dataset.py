"""Generate the synthetic dataset. Everything is fictional and reproducible from the seed.

    python datasets/generate_dataset.py --transcripts 6000 --seed 2027
    python datasets/generate_dataset.py --audio 69 --seed 2027                      (dev set, used for tuning)
    python datasets/generate_dataset.py --audio 72 --seed 4100 --audio-set test
    python datasets/generate_dataset.py --audio 72 --seed 4300 --audio-set final   (measured once, after all changes)
    python datasets/generate_dataset.py --audio 72 --seed 5100 --audio-set unseen  (the same, in sentences the engine was not built around)
    python datasets/generate_dataset.py --audio 60 --seed 5200 --audio-set danger  (correct calls in which someone reports a danger)

Output goes to datasets/generated/ (not committed). Only manifest.json is kept in Git.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from datasets.scenarios import Scenario, generate, generate_danger

OUT = HERE / "generated"
FOLDERS = {"dev": "audio"} | {s: f"audio_{s}" for s in ("test", "final", "final2", "final3", "final4", "unseen", "danger_dev", "danger")}
SNRS = {s: (30.0, 20.0, 12.0, 6.0) if s != "dev" else (20.0, 12.0, 6.0) for s in FOLDERS}


def _render(job: tuple[Scenario, float, bool, str]) -> dict[str, Any]:
    from datasets.synth_audio import render

    s, snr, stereo, folder = job
    return render(s, OUT / folder, snr, stereo)


def audio_jobs(n: int, seed: int, held_share: float, which: str = "dev") -> list[tuple[Scenario, float, bool, str]]:
    """Every scenario kind, cycling through noise levels; one in six uses two channels."""
    if which.startswith("danger"):
        picked = generate_danger(n, seed + 1, "dev" if which == "danger_dev" else "fresh")
    else:
        picked = generate(n, seed + 1, held_share=held_share, languages={"te": 0.6, "hi": 0.25, "en": 0.15}, wording="fresh" if which == "unseen" else None)
    snrs = SNRS[which]
    return [(s, snrs[i % len(snrs)], i % 6 == 5, FOLDERS[which]) for i, s in enumerate(picked)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--transcripts", type=int, default=0)
    ap.add_argument("--audio", type=int, default=0)
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--held-share", type=float, default=0.3, help="share using held-out phrasing")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--audio-set", choices=tuple(FOLDERS), default="dev")
    a = ap.parse_args()
    folder = OUT / FOLDERS[a.audio_set]
    folder.mkdir(parents=True, exist_ok=True)
    manifest_file = HERE / "manifest.json"
    manifest = json.loads(manifest_file.read_text("utf-8")) if manifest_file.exists() else {"synthetic": True}
    if a.transcripts:
        rows = generate(a.transcripts, a.seed, a.held_share)
        body = "".join(json.dumps(s.to_dict(), ensure_ascii=False) + "\n" for s in rows)
        (OUT / "scenarios.jsonl").write_text(body, "utf-8", newline="\n")
        manifest["transcripts"] = {
            "count": len(rows), "seed": a.seed, "held_share": a.held_share, "sha256": hashlib.sha256(body.encode()).hexdigest(),
            "by_kind": dict(sorted(Counter(s.kind for s in rows).items())), "by_language": dict(Counter(s.language for s in rows)),
            "by_split": dict(Counter(s.split for s in rows)), "by_expected_outcome": dict(Counter(s.expected_outcome for s in rows)),
        }  # fmt: skip
    if a.audio:
        from datasets.synth_audio import write_manifest

        jobs = audio_jobs(a.audio, a.seed, 0.0, a.audio_set)
        with ProcessPoolExecutor(a.workers) as ex:
            entries = list(ex.map(_render, jobs, chunksize=2))
        write_manifest(entries, folder)
        manifest[FOLDERS[a.audio_set]] = {
            "scenarios": len(entries), "files": sum(len(e["calls"]) for e in entries), "seed": a.seed + 1, "snr_db": list(SNRS[a.audio_set]),
            "minutes": round(sum(t["end"] - t["start"] for e in entries for c in e["calls"] for t in c["turns"]) / 60, 1),
            "by_language": dict(Counter(e["language"] for e in entries)), "phrasing": {"unseen": "fresh templates", "danger": "dev templates with fresh remarks"}.get(a.audio_set, "dev templates only (recognition is what is under test)"),
        }  # fmt: skip
    manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", "utf-8", newline="\n")
    print(json.dumps(manifest, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
