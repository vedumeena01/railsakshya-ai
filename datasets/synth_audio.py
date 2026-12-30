"""Render synthetic calls as telephone-quality audio with exact timing ground truth.

Voices are offline text-to-speech models. Private numbers are synthesised as their own chunk so
their start and end in the finished recording are known exactly. The channel model is a 300-3400
Hz band, 8 kHz sampling, G.711 mu-law companding, mains hum and coloured noise at a set SNR.
It imitates a telephone line; it is not a recording of one.
"""
from __future__ import annotations

import json
import random
import wave
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import butter, resample_poly, sosfilt

from ai_engine.asr.indic_conformer import models_dir

from .scenarios import Scenario, Turn

RATE = 8000
# (model, speaker number, espeak accent). Telugu voices also read Hindi: Telugu-accented Hindi is
# a hard but realistic condition for this zone.
Voice = tuple[str, int | None, str]
VOICES: dict[str, list[Voice]] = {
    "te": [("te-venkatesh", None, "te"), ("te-padmavathi", None, "te")],
    "hi": [("hi-rohan", None, "hi"), ("te-padmavathi", None, "hi"), ("te-venkatesh", None, "hi")],
    "en": [("en-libritts", 20, "en-us"), ("en-libritts", 105, "en-us"), ("en-libritts", 310, "en-us"), ("en-libritts", 555, "en-us")],
}


@lru_cache(maxsize=4)
def _piper(name: str) -> Any:
    import onnxruntime as ort
    from piper_tts import PiperVoice

    path = models_dir() / f"piper-{name}" / "voice.onnx"
    voice = PiperVoice.load(path)
    # The library default takes every core and a large memory arena in each worker process.
    opts = ort.SessionOptions()
    opts.intra_op_num_threads, opts.enable_cpu_mem_arena = 2, False
    voice.session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
    return voice


@lru_cache(maxsize=256)
def speak(model: str, speaker: int | None, accent: str, text: str) -> np.ndarray:
    if not text.strip():
        return np.zeros(0, np.float32)
    from piper_tts import SynthesisConfig

    v = _piper(model)
    v.config.espeak_voice = accent
    x = np.concatenate([c.audio_float_array for c in v.synthesize(text, SynthesisConfig(speaker_id=speaker))])
    sr = v.config.sample_rate
    loud = np.flatnonzero(np.abs(x) > 0.01 * max(np.abs(x).max(), 1e-6))
    x = x[loud[0] : loud[-1] + 1] if len(loud) else x
    g = int(np.gcd(sr, RATE))
    x = resample_poly(x, RATE // g, sr // g).astype(np.float32)
    return x * (0.1 / max(float(np.sqrt(np.mean(x**2))), 1e-6))


def channel(x: np.ndarray, snr_db: float, rng: np.random.Generator) -> np.ndarray:
    x = sosfilt(butter(4, [300, 3400], "band", fs=RATE, output="sos"), x)
    white = rng.standard_normal(len(x))
    rumble = sosfilt(butter(2, 700, "low", fs=RATE, output="sos"), white) * 2
    t = np.arange(len(x)) / RATE
    noise = 0.5 * white + rumble + 0.3 * np.sin(2 * np.pi * 50 * t) + 0.2 * np.sin(2 * np.pi * 150 * t)
    voiced = x[np.abs(x) > 0.02]
    power = float(np.mean(voiced**2)) if len(voiced) else 0.01
    y = x + noise * np.sqrt(power / 10 ** (snr_db / 10) / np.mean(noise**2))
    y = np.clip(y, -1, 1)
    companded = np.round(np.sign(y) * np.log1p(255 * np.abs(y)) / np.log(256) * 127) / 127
    return (np.sign(companded) * (np.expm1(np.abs(companded) * np.log(256)) / 255)).astype(np.float32)


def _turn_audio(t: Turn, voice: Voice) -> tuple[np.ndarray, float | None, float | None]:
    pause = np.zeros(int(0.12 * RATE), np.float32)
    if not t.pn_text:
        return speak(*voice, t.text), None, None
    before, after = t.text.rsplit(t.pn_text, 1) if t.text.count(t.pn_text) > 1 else t.text.split(t.pn_text)
    head, number, tail = (speak(*voice, p) for p in (before, t.pn_text, after))
    a = len(head) + len(pause)
    parts = [head, pause, number] + ([pause, tail] if len(tail) else [])
    return np.concatenate(parts), a / RATE, (a + len(number)) / RATE


def render(s: Scenario, folder: Path, snr_db: float, stereo: bool = False) -> dict[str, Any]:
    """Write one WAV per call plus exact annotations; returns the manifest entry."""
    rng, picker = np.random.default_rng(s.seed), random.Random(s.seed)
    who = dict(zip(("SM", "GK"), picker.sample(VOICES[s.language], 2), strict=True))
    clock, last_call = 0.0, 0
    placed: list[dict[str, Any]] = []
    clips: list[np.ndarray] = []
    for i, t in enumerate(s.turns):
        x, pn0, pn1 = _turn_audio(t, who[t.role])
        if not t.clear:
            x = x * 0.02  # faded out: present, but not intelligible
        previous = s.turns[i - 1] if i else None
        gap = 0.7 if previous and previous.call == t.call else (t.start - (previous.start + previous.duration) if previous else 0.8)
        start = clock + max(gap, 0.7)
        if t.after is not None and t.wait_s is not None:
            master = placed[t.after]
            start = max((master["pn_end"] or master["end"]) + t.wait_s - (pn0 or 0.0), clock + 0.7)
        clock = start + len(x) / RATE
        last_call = max(last_call, t.call)
        clips.append(x)
        placed.append({"call": t.call, "role": t.role, "act": t.act, "text": t.text, "truth": t.truth, "clear": t.clear, "start": start, "end": clock,
                       "pn_start": None if pn0 is None else start + pn0, "pn_end": None if pn1 is None else start + pn1})  # fmt: skip
    calls = []
    for c in sorted({p["call"] for p in placed}):
        mine = [i for i, p in enumerate(placed) if p["call"] == c]
        t0 = placed[mine[0]]["start"] - 0.6
        n = int((placed[mine[-1]]["end"] - t0 + 0.6) * RATE)
        tracks = np.zeros((2, n), np.float32)
        for i in mine:
            a = int((placed[i]["start"] - t0) * RATE)
            clip = clips[i][: n - a]
            tracks[0 if placed[i]["role"] == "SM" else 1, a : a + len(clip)] += clip
        out = np.stack([channel(tr, snr_db, rng) for tr in tracks]) if stereo else channel(tracks.sum(axis=0), snr_db, rng)[None]
        name = f"{s.id}-c{c}.wav"
        with wave.open(str(folder / name), "wb") as w:
            w.setnchannels(len(out))
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((np.clip(out.T, -1, 1) * 32767).astype("<i2").tobytes())
        for i in mine:
            for k in ("start", "end", "pn_start", "pn_end"):
                if placed[i][k] is not None:
                    placed[i][k] = round(placed[i][k] - t0, 3)
        calls.append({"file": name, "offset_s": round(t0, 3), "turns": [placed[i] for i in mine]})
    covered = clock + (5 if s.kind == "recording_ends" else 600)
    return {"id": s.id, "kind": s.kind, "language": s.language, "split": s.split, "snr_db": snr_db, "stereo": stereo, "seed": s.seed,
            "voices": {k: "/".join(str(p) for p in v if p is not None) for k, v in who.items()}, "expected_outcome": s.expected_outcome, "expected_rule": s.expected_rule,
            "transactions": s.transactions, "covered_until_s": round(covered, 2), "calls": calls, "synthetic": True}  # fmt: skip


def write_manifest(entries: list[dict[str, Any]], folder: Path) -> None:
    (folder / "audio_manifest.json").write_text(json.dumps({"synthetic": True, "sample_rate": RATE, "scenarios": entries}, ensure_ascii=False, indent=1), "utf-8")
