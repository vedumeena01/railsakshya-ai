"""Provider-neutral speech recognition interface.

A provider returns only what it really knows. BHASHINI's documented ASR response holds a
transcript and nothing else, so `confidence`, `words` and `scorer` are optional and stay
None when the provider gives nothing. Callers must never fill them in.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

SAMPLE_RATE = 16_000


class ASRUnavailable(RuntimeError):
    """The provider cannot run (missing model, credentials or network). Never faked."""


@dataclass(frozen=True)
class Word:
    text: str
    start: float  # seconds from the start of the audio passed in
    end: float
    confidence: float | None = None


class PhraseScorer(Protocol):
    """Scores how well alternative phrases explain the same stretch of audio."""

    def score_replacements(self, start: int, end: int, options: Sequence[str]) -> np.ndarray:
        """Log-likelihood of the utterance with words[start:end] replaced by each option."""
        ...

    def digits(self, start: int, end: int, count: int, forms: Sequence[tuple[str, str]]) -> tuple[str, float, float] | None:
        """Read exactly `count` digits from words[start:end]: (digits, cost, end s), or None."""
        ...

    def spot(self, phrases: Sequence[str], worst: float) -> list[tuple[int, float, float, float]]:
        """Where each phrase could have been spoken: (phrase index, start s, end s, cost)."""
        ...

    def with_words(self, words: list[Word]) -> PhraseScorer:
        """The same audio, with the word boundaries redrawn."""
        ...


@dataclass
class Transcript:
    text: str
    language: str
    provider: str
    model: str
    words: list[Word] | None = None
    confidence: float | None = None
    confidence_kind: str | None = None  # says what the number means, e.g. "mean CTC posterior"
    scorer: PhraseScorer | None = field(default=None, repr=False)
    metadata: dict[str, object] = field(default_factory=dict)


class ASRProvider(Protocol):
    name: str
    model: str

    def available(self) -> tuple[bool, str]: ...

    def transcribe(self, audio: np.ndarray, language: str) -> Transcript: ...
