"""BHASHINI adapter against answers shaped like the public documentation. No network is used.

These tests show that we follow the documentation. They do not show that the live service agrees with it.
"""

from __future__ import annotations

import base64
import io
import json
import wave
from collections.abc import Callable

import httpx
import numpy as np
import pytest

from ai_engine.asr.base import ASRUnavailable
from ai_engine.asr.bhashini import BhashiniASR

SECRET = "not-a-real-key-0123456789"
CALLBACK = "https://inference.example.test/services/inference/pipeline"
CONFIG = {
    "languages": [{"sourceLanguage": "te", "targetLanguageList": []}],
    "pipelineResponseConfig": [{"taskType": "asr", "config": [{"serviceId": "asr-te-service", "modelId": "m1", "language": {"sourceLanguage": "te", "sourceScriptCode": ""}}]}],
    "pipelineInferenceAPIEndPoint": {"callbackUrl": CALLBACK, "inferenceApiKey": {"name": "Authorization", "value": SECRET}, "isMultilingualEnabled": True, "isSyncApi": True},
}
ANSWER = {"pipelineResponse": [{"taskType": "asr", "config": None, "output": [{"id": None, "source": "గేట్ నంబర్ ఏడు", "target": None}], "audio": None}]}
AUDIO = np.zeros(16000, dtype=np.float32)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Callable[..., BhashiniASR]:
    monkeypatch.setenv("BHASHINI_USER_ID", "test-user")
    monkeypatch.setenv("BHASHINI_ULCA_API_KEY", SECRET)
    monkeypatch.setenv("RAILSAKSHYA_ALLOW_CLOUD_ASR", "true")

    def make(handler: Callable[[httpx.Request], httpx.Response]) -> BhashiniASR:
        return BhashiniASR(httpx.Client(transport=httpx.MockTransport(handler)))

    return make


def documented(sent: list[httpx.Request]) -> Callable[[httpx.Request], httpx.Response]:
    def answer(r: httpx.Request) -> httpx.Response:
        sent.append(r)
        return httpx.Response(200, json=ANSWER if str(r.url) == CALLBACK else CONFIG)

    return answer


def test_config_then_compute_and_nothing_invented(client: Callable[..., BhashiniASR]) -> None:
    sent: list[httpx.Request] = []
    asr = client(documented(sent))
    t = asr.transcribe(AUDIO, "te")
    assert t.text == "గేట్ నంబర్ ఏడు" and t.provider == "bhashini" and t.model == "asr-te-service"
    assert t.confidence is None and t.words is None and t.scorer is None and t.confidence_kind is None
    config, compute = sent
    assert config.headers["ulcaApiKey"] == SECRET and config.headers["userID"] == "test-user"
    assert compute.headers["Authorization"] == SECRET and "ulcaApiKey" not in compute.headers
    body = json.loads(compute.content)
    assert body["pipelineTasks"][0]["config"]["serviceId"] == "asr-te-service"
    with wave.open(io.BytesIO(base64.b64decode(body["inputData"]["audio"][0]["audioContent"]))) as w:
        assert (w.getframerate(), w.getnchannels(), w.getnframes()) == (16000, 1, 16000)
    asr.transcribe(AUDIO, "te")
    assert len(sent) == 3, "the route is asked for once per language"


def test_nothing_leaves_the_computer_unless_allowed(client: Callable[..., BhashiniASR], monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[httpx.Request] = []
    for name, value in (("RAILSAKSHYA_ALLOW_CLOUD_ASR", "false"), ("RAILSAKSHYA_ALLOW_CLOUD_ASR", ""), ("BHASHINI_ULCA_API_KEY", "")):
        with monkeypatch.context() as m:
            m.setenv(name, value)
            with pytest.raises(ASRUnavailable):
                client(documented(sent)).transcribe(AUDIO, "te")
    assert not sent


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(401, json={"message": SECRET}),
        httpx.Response(429),
        httpx.Response(500, text=SECRET),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={}),
        httpx.Response(200, json={"pipelineResponseConfig": [], "pipelineInferenceAPIEndPoint": {}}),
    ],
)
def test_failures_are_reported_without_secrets(client: Callable[..., BhashiniASR], reply: httpx.Response) -> None:
    with pytest.raises(ASRUnavailable) as e:
        client(lambda _: reply).transcribe(AUDIO, "te")
    assert SECRET not in str(e.value) and e.value.__cause__ is None


def test_network_failure_and_missing_transcript(client: Callable[..., BhashiniASR]) -> None:
    def down(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"no route {SECRET}", request=r)

    with pytest.raises(ASRUnavailable, match="ConnectError") as e:
        client(down).transcribe(AUDIO, "te")
    assert SECRET not in str(e.value)
    with pytest.raises(ASRUnavailable, match="without a transcript"):
        client(lambda r: httpx.Response(200, json={"pipelineResponse": []} if str(r.url) == CALLBACK else CONFIG)).transcribe(AUDIO, "te")
    with pytest.raises(ASRUnavailable, match="no ASR service for 'xx'"):
        client(documented([])).transcribe(AUDIO, "xx")
