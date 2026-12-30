"""Run scenarios through the engine in parallel and compare with ground truth."""
from __future__ import annotations

import os
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any

from ai_engine.pipeline import EngineConfig, analyse_segments
from ai_engine.pipeline import overall as pipeline_overall
from ai_engine.rules import RulePack, load_packs
from ai_engine.schema import Analysis
from datasets.scenarios import Scenario
from datasets.to_segments import to_segments, word_times

ROOT = Path(__file__).resolve().parents[1]
WORKERS = max(1, min(8, (os.cpu_count() or 2) // 2))


@lru_cache(maxsize=1)
def packs() -> tuple[RulePack, ...]:
    return tuple(load_packs(ROOT / "config" / "rulepacks"))


def overall(a: Analysis) -> str:
    """The same outcome the product gives for the recordings of one scenario."""
    return pipeline_overall(a.transactions, a.unlinked_event_ids).value


def run_one(job: tuple[Scenario, dict[str, Any]]) -> dict[str, Any]:
    s, opt = job
    segments, recordings, until = to_segments(s, opt.get("error_rate", 0.0), opt.get("second", False))
    heard = word_times(segments) if opt.get("word_times", True) else None
    a = analyse_segments(segments, recordings, packs(), EngineConfig(use_alternatives=opt.get("alternatives", True)), heard, until)
    flagged = {f.rule_id for t in a.transactions for f in t.findings if f.result.value in ("POTENTIAL_EXCEPTION", "MISSING_INFORMATION")}
    return {
        "id": s.id, "kind": s.kind, "language": s.language, "split": s.split, "expected": s.expected_outcome, "got": overall(a),
        "scenario_ok": [t["scenario"] for t in s.transactions] == [t.scenario for t in a.transactions],
        "rule_ok": s.expected_rule in flagged if s.expected_rule and s.expected_outcome == "POTENTIAL_DEVIATION" else None,
    }  # fmt: skip


@lru_cache(maxsize=1)
def pool() -> ProcessPoolExecutor:
    """One pool per run: starting workers costs more than the work."""
    return ProcessPoolExecutor(WORKERS)


def run_many(scenarios: Iterable[Scenario], **opt: Any) -> list[dict[str, Any]]:
    jobs = [(s, opt) for s in scenarios]
    if len(jobs) < 50:
        return [run_one(j) for j in jobs]
    return list(pool().map(run_one, jobs, chunksize=max(1, len(jobs) // (WORKERS * 8))))
