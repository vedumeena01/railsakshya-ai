"""Fixtures. The API runs for real; only speech recognition is replaced by the scenario's own text."""

from __future__ import annotations

import io
import time
import wave
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ai_engine.schema import AudioQuality, RecordingInfo
from backend.api import create_app
from backend.config import Settings
from backend.service import Service
from datasets.scenarios import Scenario, build
from datasets.to_segments import to_segments, word_times


def wav(seconds: float = 1.0, seed: int = 0, rate: int = 8000, channels: int = 1) -> bytes:
    x = (np.random.default_rng(seed).normal(0, 0.05, (int(seconds * rate), channels)) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(x.tobytes())
    return buf.getvalue()


class Scripted:
    """Stands in for speech recognition: returns the known words of the scenario for each file name."""

    def __init__(self) -> None:
        self.calls: dict[str, Any] = {}
        self.fail: Exception | None = None
        self.seen: list[str] = []

    def add(self, s: Scenario) -> list[RecordingInfo]:
        segments, infos, _ = to_segments(s)
        for i in infos:
            self.calls[i.filename] = [x for x in segments if x.recording_id == i.id]
        return infos

    def __call__(self, path: Path, info: RecordingInfo, asr: Any, language: str, progress: Any = None) -> Any:
        self.seen.append(info.filename)
        if self.fail:
            raise self.fail
        progress("transcribing", 0.5)
        source = self.calls.get(info.filename, [])
        segments = [x.model_copy(update={"id": f"{info.id}.s{i}", "recording_id": info.id}) for i, x in enumerate(source)]
        length = max((x.end for x in segments), default=1.0) + 0.5
        info.quality = AudioQuality(duration_s=length, sample_rate=8000, channels=1, peak_dbfs=-6, rms_dbfs=-20, clipping_ratio=0, snr_db=25, speech_s=length)
        return info, segments, word_times(segments)


class Api:
    def __init__(self, client: TestClient, service: Service, script: Scripted) -> None:
        self.http, self.service, self.script = client, service, script

    def get(self, path: str, **kw: Any) -> Any:
        return self.http.get("/api/v1" + path, **kw)

    def post(self, path: str, **kw: Any) -> Any:
        return self.http.post("/api/v1" + path, **kw)

    def upload(self, name: str = "a.wav", body: bytes | None = None, **form: str) -> Any:
        return self.post("/recordings", files={"file": (name, body if body is not None else wav(seed=zlib.crc32(name.encode())))}, data=form)

    def wait(self, job: str) -> dict[str, Any]:
        for _ in range(500):
            state = self.get(f"/jobs/{job}").json()
            if state["status"] in ("completed", "failed"):
                return dict(state)
            time.sleep(0.01)
        raise AssertionError("the job did not finish")

    def run(self, name: str, station: str | None = "TEST", at: float | None = None, **form: str) -> str:
        from backend.present import iso

        form |= {"station_code": station} if station else {}
        form |= {"recorded_at": iso(at) or ""} if at is not None else {}
        r = self.upload(name, **form)
        assert r.status_code == 201, r.text
        job = str(self.post("/jobs", json={"recording_id": r.json()["recording_id"]}).json()["job_id"])
        self.wait(job)
        return job

    def scenario(self, kind: str, seed: int = 7, language: str = "te", clock: bool = True) -> tuple[Scenario, list[str]]:
        s = build(kind, seed, language, "dev", f"X{seed}")
        return s, [self.run(i.filename, at=i.started_at if clock else None, data_origin="SYNTHETIC_DEMO") for i in self.script.add(s)]

    def analysis(self, job: str) -> dict[str, Any]:
        r = self.get(f"/jobs/{job}/analysis")
        assert r.status_code == 200, r.text
        return dict(r.json())


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", webapp_dir=tmp_path / "none")


@pytest.fixture
def api(settings: Settings) -> Iterator[Api]:
    script = Scripted()
    service = Service(settings, transcriber=script)
    with TestClient(create_app(settings, service)) as client:
        yield Api(client, service, script)
