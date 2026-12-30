"""BHASHINI ASR through the ULCA/Dhruva pipeline API.

Written from the public documentation (bhashini.gitbook.io/bhashini-apis, read 30 Dec 2026).
STATUS: NOT YET RUN AGAINST THE LIVE SERVICE. It has been tested only against fixtures shaped
like the documented responses, because no credentials were available.

The documented ASR response holds a transcript and nothing else: no confidence, no timestamps
and no alternatives. Those fields therefore stay None.
Sending audio here leaves the machine, so the provider must be switched on explicitly.
"""
from __future__ import annotations

import base64
import io
import os
import wave
from typing import Any

import httpx
import numpy as np

from .base import SAMPLE_RATE, ASRUnavailable, Transcript

CONFIG_URL = "https://meity-auth.ulcacontrib.org/ulca/apis/v0/model/getModelsPipeline"
PIPELINE_ID = "64392f96daac500b55c543cd"  # "MeitY" pipeline id shown in the documentation


def wav_bytes(audio: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


class BhashiniASR:
    name = "bhashini"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self.user_id = os.environ.get("BHASHINI_USER_ID", "")
        self.api_key = os.environ.get("BHASHINI_ULCA_API_KEY", "")
        self.enabled = os.environ.get("RAILSAKSHYA_ALLOW_CLOUD_ASR", "").lower() == "true"
        self.pipeline_id = os.environ.get("BHASHINI_PIPELINE_ID", PIPELINE_ID)
        self.model = "assigned by BHASHINI"
        self._client = client or httpx.Client(timeout=60)
        self._routes: dict[str, dict[str, Any]] = {}

    def available(self) -> tuple[bool, str]:
        if not self.enabled:
            return False, "cloud ASR is off; set RAILSAKSHYA_ALLOW_CLOUD_ASR=true to permit sending audio to BHASHINI"
        if not (self.user_id and self.api_key):
            return False, "set BHASHINI_USER_ID and BHASHINI_ULCA_API_KEY"
        return True, "configured (not verified until the first call)"

    def _post(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        try:
            r = self._client.post(url, headers=headers, json=body)
            r.raise_for_status()
            data = r.json()
        except httpx.HTTPStatusError as e:  # never echo headers or bodies: they hold keys and audio
            raise ASRUnavailable(f"BHASHINI returned HTTP {e.response.status_code}") from None
        except (httpx.HTTPError, ValueError) as e:
            raise ASRUnavailable(f"BHASHINI could not be reached ({type(e).__name__})") from None
        if not isinstance(data, dict):
            raise ASRUnavailable("BHASHINI sent an unexpected response")
        return data

    def _route(self, language: str) -> dict[str, Any]:
        if language not in self._routes:
            data = self._post(
                CONFIG_URL, {"userID": self.user_id, "ulcaApiKey": self.api_key},
                {"pipelineTasks": [{"taskType": "asr", "config": {"language": {"sourceLanguage": language}}}],
                 "pipelineRequestConfig": {"pipelineId": self.pipeline_id}},
            )  # fmt: skip
            try:
                configs = next(p["config"] for p in data["pipelineResponseConfig"] if p["taskType"] == "asr")
                service = next(c["serviceId"] for c in configs if c["language"]["sourceLanguage"] == language)
                endpoint = data["pipelineInferenceAPIEndPoint"]
                key = endpoint["inferenceApiKey"]
                self._routes[language] = {"url": endpoint["callbackUrl"], "headers": {key["name"]: key["value"]}, "service": service}
            except (KeyError, StopIteration, TypeError):
                raise ASRUnavailable(f"BHASHINI offered no ASR service for '{language}'") from None
        return self._routes[language]

    def transcribe(self, audio: np.ndarray, language: str) -> Transcript:
        ok, why = self.available()
        if not ok:
            raise ASRUnavailable(why)
        route = self._route(language)
        data = self._post(route["url"], route["headers"], {
            "pipelineTasks": [{"taskType": "asr", "config": {"language": {"sourceLanguage": language}, "serviceId": route["service"],
                                                              "audioFormat": "wav", "samplingRate": SAMPLE_RATE}}],
            "inputData": {"audio": [{"audioContent": base64.b64encode(wav_bytes(audio)).decode()}]},
        })  # fmt: skip
        try:
            answer = next(p for p in data["pipelineResponse"] if p["taskType"] == "asr") if "pipelineResponse" in data else data
            text = answer["output"][0]["source"]
        except (KeyError, IndexError, StopIteration, TypeError):
            raise ASRUnavailable("BHASHINI sent a response without a transcript") from None
        return Transcript(str(text or ""), language, self.name, route["service"])
