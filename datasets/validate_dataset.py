"""Check the generated dataset: structure, ground truth, reproducibility and train/test separation.

    python datasets/validate_dataset.py            exit code 1 if anything is wrong
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ai_engine.schema import Act
from datasets.phrasebank import DEV, templates
from datasets.scenarios import KINDS, generate

FORMATS = {"gate": r"\d{1,3}", "train": r"\d{5}", "pn": r"\d{2}", "direction": r"UP|DN"}


def pattern(text: str) -> str:
    """A template without its placeholders and spacing, so that near copies are found too."""
    return re.sub(r"\s+", " ", re.sub(r"\{\w+\}", "#", text)).strip()


def check_rows(rows: list[dict[str, Any]]) -> list[str]:
    bad = []
    ids = Counter(r["id"] for r in rows)
    bad += [f"duplicate id {i}" for i, n in ids.items() if n > 1]
    for r in rows:
        where = r["id"]
        if r["kind"] not in KINDS:
            bad.append(f"{where}: unknown kind {r['kind']}")
            continue
        if r["expected_outcome"] != KINDS[r["kind"]][1]:
            bad.append(f"{where}: expected outcome does not match its kind")
        last = -1.0
        for t in r["turns"]:
            if t["start"] < last or t["duration"] <= 0:
                bad.append(f"{where}: turns overlap or run backwards")
            last = t["start"]
            if t["act"] not in Act.__members__:
                bad.append(f"{where}: unknown act {t['act']}")
            if t["clear"] and not t["text"].strip():
                bad.append(f"{where}: a clear turn without text")
            bad += [f"{where}: {k}={v!r} is not a valid value" for k, v in t["truth"].items() if k in FORMATS and not re.fullmatch(FORMATS[k], v)]
    return bad


def check_split(rows: list[dict[str, Any]]) -> list[str]:
    """Held-out wording must never appear among the development wording."""
    bad = []
    seen: dict[str, set[str]] = {"dev": set(), "held": set()}
    for r in rows:
        seen[r["split"]].update(f"{r['language']}|{t['act']}|{t['text']}" for t in r["turns"] if t["text"])
    if shared := seen["dev"] & seen["held"]:
        bad.append(f"{len(shared)} identical sentences in both splits, e.g. {sorted(shared)[0]}")
    for language, table in DEV.items():
        for act in table:
            if both := set(map(pattern, templates("dev", language, act))) & set(map(pattern, templates("held", language, act))):
                bad.append(f"template used in both splits: {language} {act} {sorted(both)[0]}")
    return bad


def main() -> int:
    manifest = json.loads((HERE / "manifest.json").read_text("utf-8"))
    bad: list[str] = []
    m = manifest["transcripts"]
    f = HERE / "generated" / "scenarios.jsonl"
    scenarios = generate(m["count"], m["seed"], m["held_share"])
    body = "".join(json.dumps(s.to_dict(), ensure_ascii=False) + "\n" for s in scenarios)
    if hashlib.sha256(body.encode()).hexdigest() != m["sha256"]:
        bad.append("generating again from the seed gives different data than the manifest records")
    if f.exists() and f.read_text("utf-8") != body:
        bad.append("datasets/generated/scenarios.jsonl differs from what the seed produces")
    rows = [json.loads(line) for line in body.splitlines()]
    bad += check_rows(rows) + check_split(rows)
    missing = set(KINDS) - {r["kind"] for r in rows}
    bad += [f"no example of {k}" for k in sorted(missing)]
    names = {}
    for folder in ("audio", "audio_test", "audio_final", "audio_final2", "audio_final3"):
        index = HERE / "generated" / folder / "audio_manifest.json"
        if index.exists():
            entries = json.loads(index.read_text("utf-8"))
            entries = entries["scenarios"] if isinstance(entries, dict) else entries
            names[folder] = {e["id"] for e in entries}
            bad += [f"missing audio file {folder}/{c['file']}" for e in entries for c in e["calls"] if not (index.parent / c["file"]).exists()]
    if len(set().union(*names.values())) != sum(map(len, names.values())):
        bad.append("the same scenario is in more than one audio set")
    print(f"{len(rows)} scenarios, {len({r['kind'] for r in rows})} kinds, audio sets checked: {', '.join(names) or 'none present'}")
    print("\n".join(bad[:30]) if bad else "all checks passed")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
