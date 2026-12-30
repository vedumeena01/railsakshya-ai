"""Whisper (used for English) and Vosk (English when Whisper is not installed; otherwise for comparison)."""
from __future__ import annotations

import json
from typing import Any

import numpy as np

from .base import SAMPLE_RATE, ASRProvider, ASRUnavailable, Transcript, Word
from .indic_conformer import models_dir


class VoskASR:
    name = "vosk-local"
    model = "vosk-model-small"
    _dirs = {"en": "vosk-small-en-in", "hi": "vosk-small-hi", "te": "vosk-small-te"}

    def __init__(self) -> None:
        self._loaded: dict[str, Any] = {}

    def available(self) -> tuple[bool, str]:
        have = [lang for lang, d in self._dirs.items() if (models_dir() / d / ".complete").exists()]
        return bool(have), "languages: " + ", ".join(have) if have else "no Vosk model found; run scripts/fetch_models.py"

    def transcribe(self, audio: np.ndarray, language: str) -> Transcript:
        import vosk

        if language not in self._loaded:
            path = models_dir() / self._dirs.get(language, "missing")
            if not path.exists():
                raise ASRUnavailable(f"Vosk model for '{language}' not found")
            vosk.SetLogLevel(-1)
            self._loaded[language] = vosk.Model(str(path))
        rec = vosk.KaldiRecognizer(self._loaded[language], SAMPLE_RATE)
        rec.SetWords(True)
        rec.AcceptWaveform((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
        words = [Word(w["word"], w["start"], w["end"], w["conf"]) for w in json.loads(rec.FinalResult()).get("result", [])]
        conf = float(np.mean([w.confidence for w in words])) if words else None
        return Transcript(" ".join(w.text for w in words), language, self.name, self._dirs[language], words=words, confidence=conf,
                          confidence_kind="mean Kaldi word confidence" if words else None)  # fmt: skip


class WhisperASR:
    name = "whisper-local"
    model = "faster-whisper-small int8"

    def __init__(self, threads: int = 4) -> None:
        self.threads, self._m = threads, None

    def available(self) -> tuple[bool, str]:
        ok = (models_dir() / "faster-whisper-small" / "model.bin").exists()
        return ok, "ready" if ok else "model not found; run scripts/fetch_models.py --role baseline"

    def transcribe(self, audio: np.ndarray, language: str) -> Transcript:
        if self._m is None:
            from faster_whisper import WhisperModel

            if not self.available()[0]:
                raise ASRUnavailable(self.available()[1])
            self._m = WhisperModel(str(models_dir() / "faster-whisper-small"), device="cpu", compute_type="int8", cpu_threads=self.threads)
        # One pass at temperature 0: retries sample at random, so the same audio could give different text.
        segments, _ = self._m.transcribe(audio, language=language, beam_size=1, temperature=0.0, condition_on_previous_text=False, word_timestamps=True)
        found = list(segments)
        words = [Word(w.word.strip(), float(w.start), float(w.end), float(w.probability)) for s in found for w in s.words or []]
        sure = sum(w.confidence or 0.0 for w in words) / len(words) if words else 0.0
        return Transcript(" ".join(s.text.strip() for s in found), language, self.name, self.model, words=words, confidence=round(sure, 3), confidence_kind="mean Whisper word probability (not calibrated)")


def english_asr(threads: int = 4) -> ASRProvider:
    """On unseen test audio Whisper read 67 of 73 spoken numbers and Vosk 30 (benchmarks/results/asr.json)."""
    whisper = WhisperASR(threads)
    return whisper if whisper.available()[0] else VoskASR()
