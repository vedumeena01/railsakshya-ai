"""Audio ingestion. The original file is read, hashed and never written to.

All times refer to the original recording: resampling keeps the time axis, and nothing trims
or stretches the signal.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import istft, resample_poly, stft

from .asr.base import SAMPLE_RATE
from .schema import AudioQuality

FORMATS = {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".amr"}
MAX_DURATION_S = 4 * 3600.0


class AudioError(ValueError):
    """The file cannot be used. The message is safe to show to the user."""


@dataclass
class Audio:
    samples: np.ndarray  # float32, shape (channels, n), at SAMPLE_RATE
    sample_rate: int  # of the original file
    codec: str
    sha256: str

    @property
    def duration(self) -> float:
        return self.samples.shape[1] / SAMPLE_RATE

    @property
    def mono(self) -> np.ndarray:
        return self.samples.mean(axis=0) if len(self.samples) > 1 else self.samples[0]


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path, max_duration_s: float = MAX_DURATION_S) -> Audio:
    import av

    if path.suffix.lower() not in FORMATS:
        raise AudioError(f"unsupported file type '{path.suffix}'; use one of {', '.join(sorted(FORMATS))}")
    if path.stat().st_size == 0:
        raise AudioError("the file is empty")
    chunks: list[np.ndarray] = []
    try:
        with av.open(str(path)) as container:
            if not container.streams.audio:
                raise AudioError("the file has no audio track")
            stream = container.streams.audio[0]
            rate, codec, total = stream.rate or 0, stream.codec_context.name, 0
            to_float = av.AudioResampler(format="fltp")
            for frame in container.decode(stream):
                for f in to_float.resample(frame):
                    chunks.append(f.to_ndarray())
                    total += chunks[-1].shape[1]
                if rate and total / rate > max_duration_s:
                    raise AudioError(f"the recording is longer than {max_duration_s / 3600:.1f} hours")
    except AudioError:
        raise
    except Exception as e:  # PyAV raises many decoder-specific types
        raise AudioError(f"the file is damaged or is not audio ({type(e).__name__})") from e
    if not chunks or not rate or sum(c.shape[1] for c in chunks) < rate // 10:
        raise AudioError("the file holds less than 0.1 seconds of audio")
    raw = np.concatenate(chunks, axis=1).astype(np.float32)
    if not np.isfinite(raw).all():
        raise AudioError("the audio contains invalid samples")
    if rate != SAMPLE_RATE:
        g = int(np.gcd(rate, SAMPLE_RATE))
        raw = resample_poly(raw, SAMPLE_RATE // g, rate // g, axis=1).astype(np.float32)
    return Audio(raw, rate, codec, file_sha256(path))


def denoise(x: np.ndarray, over: float = 1.5, floor: float = 0.1, quantile: float = 0.2) -> np.ndarray:
    """Wiener filter against steady line noise, for DETECTING speech and speakers only.

    Recognition always gets the untouched signal: in benchmarks/results/frontend_*.json this
    filter multiplies the speech found on noisy lines but makes the transcript worse.
    """
    if len(x) < 1024:
        return x
    _, _, z = stft(x, SAMPLE_RATE, nperseg=512, noverlap=384)
    power = np.abs(z) ** 2
    # For noise alone the power in a bin is exponential, so a low quantile gives its mean.
    noise = np.quantile(power, quantile, axis=1, keepdims=True) / -np.log(1 - quantile)
    gain = np.maximum(1 - over * noise / np.maximum(power, 1e-12), floor)
    gain = uniform_filter1d(gain, 5, axis=1, mode="constant")
    _, y = istft(z * gain, SAMPLE_RATE, nperseg=512, noverlap=384)
    return np.ascontiguousarray(y[: len(x)], dtype=np.float32)


def _db(x: float) -> float:
    return float(20 * np.log10(max(x, 1e-6)))


def assess(audio: Audio, speech: list[tuple[float, float]]) -> AudioQuality:
    """Measure what limits recognition. Poor audio can only ever lead to review."""
    x = audio.mono
    mask = np.zeros(len(x), bool)
    for a, b in speech:
        mask[int(a * SAMPLE_RATE) : int(b * SAMPLE_RATE)] = True
    peak = float(np.abs(x).max())
    # Clipping shows as consecutive samples stuck at the ceiling, not as one loud peak.
    flat = (np.abs(x[1:]) > 0.98 * max(peak, 1e-6)) & (np.abs(np.diff(x)) < 1e-4)
    clipping = float(flat[mask[1:]].mean()) if mask[1:].any() else 0.0
    snr = None
    if mask.any() and (~mask).sum() > SAMPLE_RATE // 4:
        noise = float(np.mean(x[~mask] ** 2)) + 1e-12
        snr = 10 * float(np.log10(max(float(np.mean(x[mask] ** 2)) - noise, 1e-12) / noise))
    bandwidth = None
    if mask.any():
        s = x[mask][: SAMPLE_RATE * 60]
        n = len(s) // 1024
        if n:
            spec = (np.abs(np.fft.rfft(s[: n * 1024].reshape(n, 1024) * np.hanning(1024), axis=1)) ** 2).mean(axis=0)
            bandwidth = float(np.searchsorted(np.cumsum(spec) / spec.sum(), 0.99) * SAMPLE_RATE / 1024)
    q = AudioQuality(
        duration_s=round(audio.duration, 3), sample_rate=audio.sample_rate, channels=len(audio.samples), peak_dbfs=round(_db(peak), 1),
        rms_dbfs=round(_db(float(np.sqrt(np.mean(x**2)))), 1), clipping_ratio=round(clipping, 5), snr_db=None if snr is None else round(snr, 1),
        bandwidth_hz=None if bandwidth is None else round(bandwidth), speech_s=round(float(mask.sum()) / SAMPLE_RATE, 2),
    )  # fmt: skip
    if not mask.any():
        q.grade = "unusable"
        q.problems.append("no speech was found")
        return q
    if snr is not None and snr < 3:
        q.problems.append(f"speech is barely above the noise (signal-to-noise {snr:.0f} dB)")
    if clipping > 0.02:
        q.problems.append(f"the signal is clipped ({clipping:.1%} of speech)")
    if q.rms_dbfs < -50:
        q.problems.append("the recording is extremely quiet")
    if q.problems:
        q.grade = "poor"
    return q
