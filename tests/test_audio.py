from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from ai_engine import audio
from ai_engine.asr.base import SAMPLE_RATE
from tests.conftest import wav


def put(folder: Path, name: str, body: bytes) -> Path:
    p = folder / name
    p.write_bytes(body)
    return p


@pytest.mark.parametrize("name", ["empty.wav", "text.wav", "cut.wav"])
def test_unreadable_files_raise_a_clear_error(tmp_path: Path, name: str) -> None:
    body = {"empty.wav": b"", "text.wav": b"not audio at all" * 50, "cut.wav": wav()[:20]}[name]
    with pytest.raises(audio.AudioError):
        audio.load(put(tmp_path, name, body))


@pytest.mark.parametrize("rate", [8000, 11025, 16000, 44100, 48000])
def test_times_survive_resampling(tmp_path: Path, rate: int) -> None:
    """A click at 1.500 s must stay at 1.500 s whatever the sampling rate of the file."""
    import io
    import wave

    x = np.zeros(3 * rate)
    x[int(1.5 * rate) : int(1.5 * rate) + rate // 100] = 0.8
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    a = audio.load(put(tmp_path, "click.wav", buf.getvalue()))
    first = int(np.argmax(np.abs(a.mono) > 0.4)) / SAMPLE_RATE
    assert a.sample_rate == rate and abs(first - 1.5) < 0.002 and abs(a.duration - 3) < 0.002


def test_channels_are_kept_apart(tmp_path: Path) -> None:
    a = audio.load(put(tmp_path, "two.wav", wav(1, channels=2)))
    assert a.samples.shape[0] == 2 and abs(np.corrcoef(a.samples)[0, 1]) < 0.1


def test_loading_leaves_the_file_alone(tmp_path: Path) -> None:
    p = put(tmp_path, "a.wav", wav())
    before = p.read_bytes()
    audio.load(p)
    assert p.read_bytes() == before


def test_filter_output_has_the_same_length_and_is_finite() -> None:
    rng = np.random.default_rng(1)
    for n in (0, 100, 1023, 1024, 16001):
        y = audio.denoise(rng.normal(0, 0.1, n).astype(np.float32))
        assert len(y) == n and np.isfinite(y).all()


def test_silence_and_clipping_are_graded() -> None:
    silent = audio.assess(audio.Audio(np.zeros((1, 16000), np.float32), 8000, "pcm", ""), [])
    loud = audio.assess(audio.Audio(np.sign(np.random.default_rng(0).normal(size=(1, 16000))).astype(np.float32), 8000, "pcm", ""), [(0.0, 1.0)])
    assert silent.grade == "unusable" and loud.clipping_ratio > 0.5 and loud.grade != "good"
