"""The API must keep every promise of the contract the frontend was built on (contracts/openapi-proposed.yaml)."""

from __future__ import annotations

from typing import Any

import pytest
import yaml

from backend.config import ROOT
from scripts.export_openapi import TARGET, document
from tests.conftest import Api

PROPOSED = yaml.safe_load((ROOT / "contracts" / "openapi-proposed.yaml").read_text("utf-8"))
# Agreed changes, documented in contracts/API_CONTRACT.md: null where no model gives a number.
MAY_BE_NULL = {"overall_confidence", "role_confidence", "asr_confidence", "confidence", "snr_db", "overlap_ratio"}
OTHER_MEDIA = {("/recordings/{recording_id}/audio", "get")}


def resolve(x: Any) -> Any:
    while isinstance(x, dict) and "$ref" in x:
        node: Any = PROPOSED
        for part in x["$ref"].lstrip("#/").split("/"):
            node = node[part]
        x = node
    return x


def problems(value: Any, schema: Any, path: str = "$") -> list[str]:
    s = resolve(schema)
    if value is None:
        kinds = s.get("type")
        ok = s.get("nullable") or (isinstance(kinds, list) and "null" in kinds) or path.rsplit(".", 1)[-1] in MAY_BE_NULL or any(resolve(o).get("type") == "null" for o in s.get("anyOf", s.get("oneOf", [])))
        return [] if ok else [f"{path} is null"]
    for part in s.get("allOf", []):
        if got := problems(value, part, path):
            return got
    if options := s.get("anyOf") or s.get("oneOf"):
        tried = [problems(value, o, path) for o in options]
        return [] if [] in tried else tried[0]
    kind = s.get("type")
    kind = next((k for k in kind if k != "null"), None) if isinstance(kind, list) else kind
    if "enum" in s and value not in s["enum"]:
        return [f"{path}={value!r} is not in {s['enum']}"]
    types = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}
    if kind in types and (not isinstance(value, types[kind]) or (kind in ("integer", "number") and isinstance(value, bool))):
        return [f"{path} should be {kind}, got {type(value).__name__}"]
    out = []
    if isinstance(value, dict):
        out += [f"{path}.{k} is missing" for k in s.get("required", []) if k not in value]
        for k, sub in s.get("properties", {}).items():
            if k in value and not (value[k] is None and k not in s.get("required", [])):
                out += problems(value[k], sub, f"{path}.{k}")
    if isinstance(value, list) and "items" in s:
        for i, v in enumerate(value):
            out += problems(v, s["items"], f"{path}[{i}]" if not isinstance(v, int | float) else path)
    return out


def matches(path: str, method: str, status: int, body: Any) -> None:
    answer = resolve(PROPOSED["paths"][path][method]["responses"][str(status)])
    assert problems(body, answer["content"]["application/json"]["schema"]) == []


def test_every_proposed_route_exists(api: Api) -> None:
    mine = api.http.app.openapi()["paths"]  # type: ignore[attr-defined]
    for path, methods in PROPOSED["paths"].items():
        for method in methods:
            assert method in mine["/api/v1" + path], (path, method)


@pytest.mark.parametrize("kind", ["normal", "late_pn", "unlabelled_reply", "two_gates", "permission", "cancelled"])
def test_answers_fit_the_proposed_schemas(api: Api, kind: str) -> None:
    _, jobs = api.scenario(kind)
    j = jobs[0]
    for path in ("/health", "/system/status", "/rule-packs", "/dashboard/summary", "/jobs"):
        matches(path, "get", 200, api.get(path).json())
    for path in ("/jobs/{job_id}", "/jobs/{job_id}/analysis"):
        matches(path, "get", 200, api.get(path.format(job_id=j)).json())
    r = api.post(f"/jobs/{j}/reviews", json={"decision": "ACCEPT_AI", "reviewer_name": "Test Person", "comment": "agreed"})
    matches("/jobs/{job_id}/reviews", "post", 201, r.json())
    matches("/jobs/{job_id}/reviews", "get", 200, api.get(f"/jobs/{j}/reviews").json())
    matches("/jobs/{job_id}/analysis", "get", 200, api.get(f"/jobs/{j}/analysis").json())


def test_upload_and_errors_fit(api: Api) -> None:
    r = api.upload()
    matches("/recordings", "post", 201, r.json())
    matches("/jobs", "post", 202, api.post("/jobs", json={"recording_id": r.json()["recording_id"]}).json())
    matches("/recordings", "post", 409, api.upload().json())
    matches("/jobs/{job_id}", "get", 404, api.get("/jobs/none").json())


def test_published_contract_is_current() -> None:
    assert TARGET.read_text("utf-8") == document()
