"""Find speech and tell the voices apart. Voices are labels (S1, S2), never identities.

A two-channel logger gives one party per channel, which beats any algorithm, so it is used
when present. Otherwise pyannote segmentation finds turns and overlaps, and WeSpeaker
embeddings group them. No voiceprint is stored.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .asr.base import SAMPLE_RATE, ASRUnavailable
from .audio import denoise
from .asr.indic_conformer import models_dir

MERGE_GAP_S, MIN_TURN_S, MAX_TURN_S = 0.8, 0.3, 18.0
# Low on purpose: speech that is missed is a hidden gap, noise that is kept is only extra work.
VAD_THRESHOLD = 0.2


@dataclass
class Turn:
    start: float
    end: float
    speaker: str
    channel: int | None = None
    overlap: bool = False


@lru_cache(maxsize=1)
def _vad():  # type: ignore[no-untyped-def]
    import sherpa_onnx

    path = models_dir() / "silero-vad" / "model.onnx"
    if not path.exists():
        raise ASRUnavailable(f"voice activity model not found at {path}; run scripts/fetch_models.py")
    c = sherpa_onnx.VadModelConfig()
    c.silero_vad.model, c.silero_vad.threshold = str(path), VAD_THRESHOLD
    c.silero_vad.min_silence_duration, c.silero_vad.min_speech_duration, c.silero_vad.max_speech_duration = 0.35, 0.2, MAX_TURN_S
    c.sample_rate = SAMPLE_RATE
    return c


def speech_regions(x: np.ndarray) -> list[tuple[float, float]]:
    import sherpa_onnx

    vad = sherpa_onnx.VoiceActivityDetector(_vad(), buffer_size_in_seconds=60)
    out: list[tuple[float, float]] = []

    def drain() -> None:
        while not vad.empty():
            s = vad.front
            out.append((s.start / SAMPLE_RATE, (s.start + len(s.samples)) / SAMPLE_RATE))
            vad.pop()

    for i in range(0, len(x), 512):
        vad.accept_waveform(np.ascontiguousarray(x[i : i + 512]))
        drain()
    vad.flush()
    drain()
    return out


@lru_cache(maxsize=1)
def _diarizer():  # type: ignore[no-untyped-def]
    import sherpa_onnx as so

    seg, emb = models_dir() / "speaker-segmentation" / "model.onnx", models_dir() / "speaker-embedding" / "model.onnx"
    for p in (seg, emb):
        if not p.exists():
            raise ASRUnavailable(f"speaker model not found at {p}; run scripts/fetch_models.py")
    config = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(seg)), num_threads=2),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=str(emb), num_threads=2),
        clustering=so.FastClusteringConfig(num_clusters=2),
        min_duration_on=0.2, min_duration_off=0.3,
    )  # fmt: skip
    return so.OfflineSpeakerDiarization(config)


def _merge(turns: list[Turn]) -> list[Turn]:
    out: list[Turn] = []
    for t in sorted(turns, key=lambda t: t.start):
        prev = next((p for p in reversed(out) if p.speaker == t.speaker), None)
        between = prev is not None and any(o.speaker != t.speaker and o.end > prev.end - 0.1 and o.start < t.start for o in turns)
        if prev and not between and t.start - prev.end <= MERGE_GAP_S and t.end - prev.start <= MAX_TURN_S:
            prev.end = max(prev.end, t.end)
        else:
            out.append(Turn(t.start, t.end, t.speaker, t.channel))
    out = [t for t in out if t.end - t.start >= MIN_TURN_S]
    for a in out:
        shared = sum(max(0.0, min(a.end, b.end) - max(a.start, b.start)) for b in out if b is not a and b.speaker != a.speaker)
        a.overlap = shared > max(0.5, 0.2 * (a.end - a.start))
    return out


def turns(samples: np.ndarray) -> tuple[list[Turn], str]:
    """Speaker turns and the method used. `samples` has shape (channels, n)."""
    if len(samples) == 2 and _independent(samples):
        found = [Turn(a, b, f"S{c + 1}", c) for c in (0, 1) for a, b in speech_regions(denoise(samples[c]))]
        return _merge(found), "channels"
    x = denoise(samples.mean(axis=0) if len(samples) > 1 else samples[0])
    speech = speech_regions(x)
    if not speech:
        return [], "none"
    result = _diarizer().process(np.ascontiguousarray(x)).sort_by_start_time()
    found = [Turn(s.start, s.end, f"S{s.speaker + 1}") for s in result]
    # Speech the diarizer missed is kept with an unknown speaker rather than lost.
    for a, b in speech:
        covered = sum(max(0.0, min(b, t.end) - max(a, t.start)) for t in found)
        if covered < 0.3 * (b - a):
            found.append(Turn(a, b, "S?"))
    return _merge(found), "embeddings"


def _independent(samples: np.ndarray) -> bool:
    """Two channels that carry different speech, not one signal copied twice."""
    a, b = samples[0], samples[1]
    if min(a.std(), b.std()) < 1e-4:
        return False
    return abs(float(np.corrcoef(a, b)[0, 1])) < 0.5
