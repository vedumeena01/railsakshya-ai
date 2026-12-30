"""AI4Bharat IndicConformer (CTC, ONNX int8) on CPU, with acoustic phrase scoring.

Beyond a transcript, the CTC posteriors let us ask a question that matters here: "how well
would *this other number* have explained the same audio?" `CTCScorer` answers it with the
standard CTC forward algorithm, which is what makes the plausible-readings analysis a
measurement rather than a guess.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import numpy as np

from .base import SAMPLE_RATE, ASRUnavailable, Transcript, Word
from .ctc import FRAME_S, HOP, CTCScorer, Tokenizer, ctc_align

N_FFT, WIN, N_MELS = 512, 400, 80


def models_dir() -> Path:
    return Path(os.environ.get("RAILSAKSHYA_MODELS_DIR", Path.home() / ".railsakshya" / "models"))


@lru_cache(maxsize=1)
def _mel_filterbank() -> np.ndarray:
    """Slaney-scale, area-normalised mel filters (the NeMo/librosa default)."""

    def to_mel(f: np.ndarray) -> np.ndarray:
        return np.where(f < 1000, f * 3 / 200, 15 + np.log(np.maximum(f, 1e-9) / 1000) / (np.log(6.4) / 27))

    def to_hz(m: np.ndarray) -> np.ndarray:
        return np.where(m < 15, m * 200 / 3, 1000 * np.exp((np.log(6.4) / 27) * (m - 15)))

    top = float(to_mel(np.array([SAMPLE_RATE / 2]))[0])
    edges = to_hz(np.linspace(0, top, N_MELS + 2))
    freqs = np.linspace(0, SAMPLE_RATE / 2, N_FFT // 2 + 1)
    lower = (freqs[None] - edges[:-2, None]) / (edges[1:-1] - edges[:-2])[:, None]
    upper = (edges[2:, None] - freqs[None]) / (edges[2:] - edges[1:-1])[:, None]
    return (np.maximum(0, np.minimum(lower, upper)) * (2 / (edges[2:] - edges[:-2]))[:, None]).astype(np.float32)


def log_mel(audio: np.ndarray) -> np.ndarray:
    """NeMo-compatible 80-bin log-mel features, normalised per feature."""
    x = np.concatenate([audio[:1], audio[1:] - 0.97 * audio[:-1]]).astype(np.float32)
    x = np.pad(x, N_FFT // 2)
    frames = np.lib.stride_tricks.sliding_window_view(x, N_FFT)[::HOP]
    window = np.pad(np.hanning(WIN).astype(np.float32), (N_FFT - WIN) // 2)
    power = np.abs(np.fft.rfft(frames * window, axis=1)).astype(np.float32) ** 2
    feats = np.log(power @ _mel_filterbank().T + 2.0**-24).T
    std = feats.std(axis=1, ddof=1, keepdims=True) if feats.shape[1] > 1 else 1.0
    return ((feats - feats.mean(axis=1, keepdims=True)) / (std + 1e-5)).astype(np.float32)


class IndicConformerASR:
    name = "indicconformer-local"

    def __init__(self, threads: int = 4) -> None:
        self.model = "ai4bharat/indicconformer_stt_{lang}_hybrid_ctc_rnnt_large (CTC, ONNX int8)"
        self.threads = threads
        self._loaded: dict[str, tuple[object, Tokenizer]] = {}

    def _dir(self, language: str) -> Path:
        return models_dir() / f"indicconformer-{language}"

    def languages(self) -> list[str]:
        return [lang for lang in ("te", "hi") if (self._dir(lang) / "model.int8.onnx").exists()]

    def available(self) -> tuple[bool, str]:
        langs = self.languages()
        if langs:
            return True, "languages: " + ", ".join(langs)
        return False, f"no model in {models_dir()}; run scripts/fetch_models.py"

    def _load(self, language: str) -> tuple[object, Tokenizer]:
        if language not in self._loaded:
            d = self._dir(language)
            if not (d / "model.int8.onnx").exists():
                raise ASRUnavailable(f"IndicConformer model for '{language}' not found in {d}")
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = self.threads
            session = ort.InferenceSession(str(d / "model.int8.onnx"), opts, providers=["CPUExecutionProvider"])
            self._loaded[language] = (session, Tokenizer(d / "vocab.txt"))
        return self._loaded[language]

    def log_probs(self, audio: np.ndarray, language: str) -> tuple[np.ndarray, Tokenizer]:
        session, tok = self._load(language)
        feats = log_mel(audio)
        feed = {"audio_signal": feats[None], "length": np.array([feats.shape[1]], np.int64)}
        out = np.asarray(session.run(None, feed)[0][0], dtype=np.float64)  # type: ignore[attr-defined]
        return out - np.logaddexp.reduce(out, axis=1, keepdims=True), tok

    def align(self, audio: np.ndarray, language: str, text: str) -> tuple[list[Word], CTCScorer] | None:
        """Give times and a scorer to text from a recogniser that returns neither (BHASHINI)."""
        logp, tok = self.log_probs(audio, language)
        words = text.split()
        encoded = [tok.encode_word(w) for w in words]
        if not words or any(e is None for e in encoded):
            return None  # e.g. Latin digits: this model has no tokens for them
        ids = [i for e in encoded for i in e or []]
        spans = ctc_align(logp, ids, tok.blank) if 2 * len(ids) + 1 <= 2 * len(logp) else None
        if spans is None:
            return None
        out, at = [], 0
        for w, e in zip(words, encoded, strict=True):
            n = len(e or [])
            first, last = spans[at][0], spans[at + n - 1][1]
            score = np.mean([logp[a : b + 1, i].max() for (a, b), i in zip(spans[at : at + n], e or [], strict=True)])
            out.append(Word(w, first * FRAME_S, (last + 1) * FRAME_S, float(np.exp(score))))
            at += n
        return out, CTCScorer(logp, out, tok)

    def transcribe(self, audio: np.ndarray, language: str) -> Transcript:
        if len(audio) < WIN:
            return Transcript("", language, self.name, self.model.format(lang=language), words=[])
        logp, tok = self.log_probs(audio, language)
        path = logp.argmax(axis=1)
        words: list[Word] = []
        pieces: list[str] = []
        scores: list[float] = []
        begin = last = 0

        def flush() -> None:
            if pieces:
                words.append(
                    Word("".join(pieces), begin * FRAME_S, (last + 1) * FRAME_S, float(np.exp(np.mean(scores))))
                )
            pieces.clear()
            scores.clear()

        previous = tok.blank
        for t, k in enumerate(path):
            if k != tok.blank and k != previous:
                piece = tok.tokens[k]
                if piece.startswith(tok.SPACE):
                    flush()
                    piece = piece[1:]
                if not pieces:
                    begin = t
                pieces.append(piece)
                scores.append(float(logp[t, k]))
                last = t
            previous = k
        flush()
        words = [w for w in words if w.text]
        conf = float(np.mean([w.confidence for w in words if w.confidence is not None])) if words else None
        return Transcript(
            " ".join(w.text for w in words), language, self.name, self.model.format(lang=language),
            words=words, confidence=conf, confidence_kind="mean CTC token posterior (uncalibrated)" if words else None,
            scorer=CTCScorer(logp, words, tok),
        )
