"""Audio file to transcribed, speaker-labelled segments."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import audio as audio_io
from . import diarize, lexicon
from .asr.base import SAMPLE_RATE, ASRProvider, ASRUnavailable, Transcript
from .asr.indic_conformer import IndicConformerASR
from .extract import normalise
from .numbers import is_number
from .pipeline import Heard
from .schema import AudioQuality, RecordingInfo, Segment

PAD_S = 0.15


@dataclass
class ASRConfig:
    primary: ASRProvider
    second: ASRProvider | None = None  # used only to expose disagreement
    aligner: IndicConformerASR | None = None  # adds times to a primary that returns none
    fallback: dict[str, ASRProvider] = field(default_factory=dict)  # language -> provider
    min_confidence: float = 0.55  # below this a segment counts as not intelligible
    languages: tuple[str, ...] = ("te", "hi")


def _crop(audio: audio_io.Audio, t: diarize.Turn) -> tuple[np.ndarray, float]:
    x = audio.samples[t.channel] if t.channel is not None else audio.mono
    a = max(0, int((t.start - PAD_S) * SAMPLE_RATE))
    return x[a : int((t.end + PAD_S) * SAMPLE_RATE)], a / SAMPLE_RATE


def detect_language(audio: audio_io.Audio, turns: list[diarize.Turn], cfg: ASRConfig) -> str:
    """Try each language model on the longest turns; keep the one that gives confident, meaningful words.

    Confidence alone misleads: a model hearing the wrong language is often sure of nonsense. On the tuning
    audio the share of protocol words raised correct choices from 35 to 41 of 45 (results/language.json).
    """
    if len(cfg.languages) == 1:
        return cfg.languages[0]
    longest = sorted(turns, key=lambda t: t.start - t.end)[:2]
    model = cfg.aligner or cfg.primary
    scores = {}
    for lang in cfg.languages:
        got = [model.transcribe(_crop(audio, t)[0], lang) for t in longest]
        sure = [t.confidence for t in got if t.confidence is not None]
        words = [w for t in got for w in t.text.split()]
        meant = sum(lexicon.known(w) or is_number(w) for w in words) / max(1, len(words))
        scores[lang] = meant * (float(np.mean(sure)) if sure else 1.0)
    return max(scores, key=lambda k: scores[k])


def _hear(x: np.ndarray, language: str, cfg: ASRConfig) -> tuple[Transcript, Heard]:
    provider = cfg.fallback.get(language, cfg.primary)
    t = provider.transcribe(x, language)
    if t.words is not None or not t.text:
        return t, Heard(words=t.words, scorer=t.scorer)
    if cfg.aligner and language in cfg.aligner.languages():
        found = cfg.aligner.align(x, language, t.text)
        if found:
            t.metadata["aligned_by"] = cfg.aligner.name
            return t, Heard(words=found[0], scorer=found[1])
    return t, Heard()


def transcribe_recording(path: Path, info: RecordingInfo, cfg: ASRConfig, language: str = "auto",
                         progress: Callable[[str, float], None] = lambda stage, share: None) -> tuple[RecordingInfo, list[Segment], dict[str, Heard]]:  # fmt: skip
    """Run validation, diarization and recognition. Model failures raise; nothing is made up."""
    progress("reading audio", 0.0)
    audio = audio_io.load(path)
    if info.sha256 and info.sha256 != audio.sha256:
        raise audio_io.AudioError("the file no longer matches the hash recorded when it was received")
    progress("finding speakers", 0.1)
    turns, how = diarize.turns(audio.samples)
    quality: AudioQuality = audio_io.assess(audio, [(t.start, t.end) for t in turns])
    info = info.model_copy(update={"sha256": audio.sha256, "quality": quality})
    if not turns:
        return info, [], {}
    if language == "auto":
        language = detect_language(audio, turns, cfg)
    segments: list[Segment] = []
    heard: dict[str, Heard] = {}
    for i, turn in enumerate(turns):
        progress("transcribing", 0.2 + 0.7 * i / len(turns))
        x, start = _crop(audio, turn)
        t, h = _hear(x, language, cfg)
        second = None
        if cfg.second:
            try:
                second = cfg.second.transcribe(x, language).text
            except ASRUnavailable:
                second = None  # optional cross-check: its absence is recorded, not hidden
        clear = bool(t.text.strip()) and (t.confidence is None or t.confidence >= cfg.min_confidence)
        seg = Segment(
            id=f"{info.id}.s{i}", recording_id=info.id, start=round(start, 3), end=round(start + len(x) / SAMPLE_RATE, 3), speaker=turn.speaker,
            overlap=turn.overlap, text=t.text, normalized=normalise(t.text), language=language, asr_provider=t.provider, asr_model=t.model,
            asr_confidence=t.confidence, asr_confidence_kind=t.confidence_kind, second_text=second, intelligible=clear, notes=[f"speakers separated by {how}"],
        )  # fmt: skip
        if cfg.second and second is None:
            seg.notes.append("second recogniser unavailable")
        if t.metadata.get("aligned_by"):
            seg.notes.append(f"word times from {t.metadata['aligned_by']} alignment")
        segments.append(seg)
        heard[seg.id] = h
    return info, segments, heard
