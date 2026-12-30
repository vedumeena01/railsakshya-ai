"""The real speech models on the sample calls. Skipped where the models are not installed.

    pytest -m models
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from ai_engine.asr.baselines import english_asr
from ai_engine.asr.indic_conformer import IndicConformerASR
from ai_engine.pipeline import analyse_segments
from ai_engine.recordings import ASRConfig, transcribe_recording
from ai_engine.rules import load_packs
from ai_engine.schema import Act, Analysis, RecordingInfo, Role

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
asr = IndicConformerASR(4)
pytestmark = [pytest.mark.models, pytest.mark.slow, pytest.mark.skipif(not asr.available()[0], reason="speech models are not installed")]


def listen(prefix: str, language: str = "auto") -> tuple[Analysis, float, float]:
    """Run every call of one sample scenario through recognition and judgement."""
    scenario = next(s for s in json.loads((SAMPLES / "samples.json").read_text("utf-8"))["scenarios"] if s["calls"][0]["file"].startswith(prefix))
    recordings, segments, heard = [], [], {}
    t0 = time.perf_counter()
    for c in scenario["calls"]:
        info = RecordingInfo(id=c["file"][:-4], sha256="", filename=c["file"], started_at=1_798_600_000.0 + c["offset_s"], clock_uncertainty_s=1.0, synthetic=True)
        info, s, h = transcribe_recording(SAMPLES / c["file"], info, ASRConfig(primary=asr, aligner=asr, fallback={"en": english_asr()}), language)
        recordings.append(info)
        segments += s
        heard |= h
    took = time.perf_counter() - t0
    result = analyse_segments(segments, recordings, load_packs(ROOT / "config" / "rulepacks"), heard=heard)
    return result, took, sum(r.quality.duration_s for r in recordings if r.quality)


def test_a_clean_telugu_call_is_understood_in_reasonable_time() -> None:
    a, took, seconds = listen("S4101-00064")
    acts = {e.act for e in a.events}
    assert {Act.INSTRUCT_CLOSE, Act.READBACK, Act.GATE_CLOSED} <= acts
    assert {s.role for s in a.segments} >= {Role.SM, Role.GK}
    assert {s.language for s in a.segments} == {"te"}, "the language was detected, not given"
    t = a.transactions[0]
    assert t.gate and t.train and t.master_pn and t.gate_pn
    assert all(e.start >= 0 and e.end > e.start for e in a.events)
    assert took / seconds < 1.5, f"{took:.0f} s for {seconds:.0f} s of audio"


def test_the_same_audio_gives_the_same_answer() -> None:
    first, second = (listen("S4101-00016")[0] for _ in range(2))
    assert [s.text for s in first.segments] == [s.text for s in second.segments]
    assert [t.outcome for t in first.transactions] == [t.outcome for t in second.transactions]
