"""Turn a synthetic scenario into engine input at transcript level (no audio involved)."""
from __future__ import annotations

import random

from ai_engine.asr.base import Word
from ai_engine.numbers import spoken_forms
from ai_engine.pipeline import Heard
from ai_engine.schema import HUMAN_TRANSCRIPT, RecordingInfo, Segment

from .scenarios import Scenario, Turn

EPOCH = 1_798_000_000.0  # an arbitrary fixed moment in December 2026


def misheard(turn: Turn, language: str, rate: float, rng: random.Random) -> str:
    """Swap number words for other number words, as a recogniser does. Nothing else changes."""
    units = spoken_forms("0123456789", language)
    vocab = [w for form in units for w in form.split()]
    return " ".join(rng.choice(vocab) if w in vocab and rng.random() < rate else w for w in turn.text.split())


def to_segments(s: Scenario, error_rate: float = 0.0, second: bool = False, seed: int = 0) -> tuple[list[Segment], list[RecordingInfo], float]:
    rng = random.Random(f"{s.seed}-{seed}")
    segments, recordings = [], []
    for call in sorted({t.call for t in s.turns}):
        turns = [t for t in s.turns if t.call == call]
        t0 = turns[0].start - 0.5
        rid = f"{s.id}-c{call}"
        recordings.append(RecordingInfo(id=rid, sha256="", filename=f"{rid}.wav", started_at=EPOCH + t0, clock_uncertainty_s=1.0, synthetic=True))
        names = rng.sample(["S1", "S2"], 2)  # speaker numbers carry no meaning
        for i, t in enumerate(turns):
            segments.append(Segment(
                id=f"{rid}.s{i}", recording_id=rid, start=t.start - t0, end=t.start - t0 + t.duration, language=s.language,
                speaker=names[t.role == "GK"], text=misheard(t, s.language, error_rate, rng) if t.clear else "", intelligible=t.clear,
                second_text=(misheard(t, s.language, error_rate, rng) if t.clear else "") if second else None, asr_provider="simulated-recogniser" if error_rate else HUMAN_TRANSCRIPT,
            ))  # fmt: skip
    return segments, recordings, EPOCH + (s.covered_until or 0)


def word_times(segments: list[Segment]) -> dict[str, Heard]:
    """Word times spread by character share: a stand-in for a recogniser that supplies them."""
    out = {}
    for s in segments:
        words, at, total = [], 0, sum(len(w) + 1 for w in s.text.split())
        for w in s.text.split():
            a, at = at, at + len(w) + 1
            span = s.end - s.start
            words.append(Word(w, a / total * span, at / total * span))
        out[s.id] = Heard(words=words)
    return out
