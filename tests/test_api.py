from __future__ import annotations

import csv
import io
import json
import logging
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ai_engine.asr.base import ASRUnavailable
from backend.api import create_app
from backend.config import ConfigError, Settings
from backend.report import safe
from backend.service import Service
from datasets.scenarios import build
from tests.conftest import Api, Scripted, wav

REVIEW = {"reviewer_name": "Test Reviewer", "comment": "listened to the clip"}


def error(r):  # type: ignore[no-untyped-def]
    body = r.json()["error"]
    assert set(body) == {"code", "message", "retryable", "details", "request_id"} and body["request_id"]
    return body


# --- happy path ------------------------------------------------------------------------------------
@pytest.mark.parametrize(("kind", "verdict"), [("normal", "COMPLIANT"), ("wrong_pn_readback", "POTENTIAL_DEVIATION"), ("borderline_time", "REVIEW_REQUIRED")])
def test_outcome_reaches_the_client(api: Api, kind: str, verdict: str) -> None:
    s, jobs = api.scenario(kind)
    verdicts = {api.analysis(j)["overall_verdict"] for j in jobs}
    assert verdict in verdicts
    a = api.analysis(jobs[0])
    t = a["transactions"][0]
    truth = s.turns[0].truth
    assert (t["gate_id"], t["train_number"], t["direction"], t["master_pn"]) == (truth["gate"], truth["train"], truth["direction"], truth["pn"])
    assert a["data_origin"] == "SYNTHETIC_DEMO" and "DEMONSTRATION" in a["disclaimer"]


def test_every_finding_points_to_real_evidence(api: Api) -> None:
    _, jobs = api.scenario("late_pn")
    for a in map(api.analysis, jobs):
        own = {s["segment_id"]: s for s in a["transcript_segments"]}
        for r in a["rule_evaluations"]:
            if r["status"] == "FAIL":
                assert r["evidence_segment_ids"], r
        for s in own.values():
            for x in s["extracted_spans"]:
                assert s["text_original"][x["start_char"] : x["end_char"]] == x["raw_text"]


def test_interval_is_measured_across_two_recordings(api: Api) -> None:
    _, jobs = api.scenario("late_pn")
    a = api.analysis(jobs[0])
    t = a["transactions"][0]
    assert t["observed_interval_sec"] > t["expected_interval_sec"]["max"] == 130
    timing = next(r for r in a["rule_evaluations"] if r["category"] == "TIMING")
    assert timing["status"] == "FAIL" and timing["expected_value"] == "110-130 s"


def test_missing_departure_notice_is_information_only(api: Api) -> None:
    for seed in range(6):
        _, jobs = api.scenario("normal", seed)
        a = api.analysis(jobs[-1])
        note = [r for r in a["rule_evaluations"] if r["category"] == "DEPARTURE_ASSURANCE"]
        assert note and all(r["status"] != "FAIL" and r["severity"] == "INFO" and not r["requires_human_review"] for r in note)
        assert a["overall_verdict"] == "COMPLIANT"
    assert all(i["exception_count"] == 0 for i in api.get("/jobs").json()["items"])


def test_unknown_confidence_is_null_not_invented(api: Api) -> None:
    _, jobs = api.scenario("normal")
    a = api.analysis(jobs[0])
    assert a["overall_confidence"] is None
    assert all(s["asr_confidence"] is None for s in a["transcript_segments"])  # the scripted text carries no score


# --- a recording in which nothing is understood is never compliant -----------------------------------
def test_silence_or_unknown_speech_needs_review(api: Api) -> None:
    job = api.run("nothing.wav")
    a = api.analysis(job)
    assert a["overall_verdict"] == "REVIEW_REQUIRED" and a["transactions"] == [] and a["review_status"] == "PENDING"


def test_message_nobody_understood_keeps_the_recording_open(api: Api) -> None:
    from ai_engine.schema import HUMAN_TRANSCRIPT, Segment

    infos = api.script.add(build("previous_train", 7, "te", "dev", "Xq"))
    call = api.script.calls[infos[0].filename]
    call.append(Segment(id="z", recording_id="r", start=call[-1].end + 2, end=call[-1].end + 5, text="something altogether different was said here", language="en", asr_provider=HUMAN_TRANSCRIPT))
    job = api.run(infos[0].filename)
    a = api.analysis(job)
    note = next(r for r in a["rule_evaluations"] if r["rule_id"] == "S02")
    assert a["overall_verdict"] == "REVIEW_REQUIRED" and {t["verdict"] for t in a["transactions"]} == {"COMPLIANT"}
    assert {"nothing new", "instruction to close", "cancellation", "danger"} <= set(note["question"]["options"])  # unknown wording is not a dead end
    r = api.post(f"/jobs/{job}/reviews", json=REVIEW | {"decision": "CORRECT_FIELDS", "answers": [note["question"]["answers"]["nothing new"]]})
    assert r.status_code == 201
    a = api.analysis(job)
    assert a["overall_verdict"] == "REVIEW_REQUIRED" and a["reviewed"]["overall_verdict"] == "COMPLIANT"


# --- input handling ------------------------------------------------------------------------------------
@pytest.mark.parametrize(("name", "body", "status", "code"), [
    ("a.txt", b"hello", 415, "UNSUPPORTED_MEDIA_TYPE"), ("a.wav", b"", 400, "AUDIO_UNREADABLE"), ("a.wav", b"RIFF" + b"\0" * 500, 400, "AUDIO_UNREADABLE"),
    ("a.mp3", b"\xff\xfb" + b"junk" * 200, 400, "AUDIO_UNREADABLE"), ("a.wav", wav(0.01), 400, "AUDIO_UNREADABLE"),
])  # fmt: skip
def test_bad_files_are_refused_and_not_kept(api: Api, name: str, body: bytes, status: int, code: str) -> None:
    r = api.upload(name, body)
    assert (r.status_code, error(r)["code"]) == (status, code)
    folder = api.service.settings.recordings_dir
    assert not folder.exists() or list(folder.iterdir()) == []


def test_file_size_limit(tmp_path) -> None:  # type: ignore[no-untyped-def]
    st = Settings(data_dir=tmp_path, max_upload_mb=1, webapp_dir=tmp_path / "none")
    with TestClient(create_app(st, Service(st, transcriber=Scripted()))) as http:
        for seconds in (80.0, 200.0):  # just over the limit, and far over (refused before reading)
            r = http.post("/api/v1/recordings", files={"file": ("a.wav", wav(seconds))})
            assert (r.status_code, error(r)["code"]) == (413, "FILE_TOO_LARGE")


@pytest.mark.parametrize(("form", "code"), [({"recorded_at": "yesterday"}, "INVALID_TIME"), ({"recorded_at": "2026-12-01T10:00:00"}, "INVALID_TIME"),
                                            ({"recorded_at": "2099-01-01T00:00:00Z"}, "INVALID_TIME"), ({"language_hint": "fr"}, "INVALID_REQUEST"), ({"station_code": "<script>"}, "INVALID_REQUEST")])  # fmt: skip
def test_bad_form_values(api: Api, form: dict[str, str], code: str) -> None:
    r = api.upload("a.wav", **form)
    assert (r.status_code, error(r)["code"]) == (400, code)
    assert "<script>" not in r.text


def test_duplicate_is_reported_once(api: Api) -> None:
    first = api.upload("a.wav", wav(seed=1)).json()["recording_id"]
    r = api.upload("other-name.wav", wav(seed=1))
    assert r.status_code == 409 and error(r)["details"]["duplicate_of"] == first


def test_file_name_cannot_escape_the_folder(api: Api) -> None:
    r = api.upload("..\\..\\evil/../../x.wav")
    assert r.status_code == 201 and r.json()["filename"] == "x.wav"
    assert [p.parent for p in api.service.settings.data_dir.rglob("*.wav")] == [api.service.settings.recordings_dir]


def test_original_recording_is_never_changed(api: Api) -> None:
    body = wav(2, seed=5)
    rid = api.upload("a.wav", body).json()["recording_id"]
    job = api.post("/jobs", json={"recording_id": rid}).json()["job_id"]
    api.wait(job)
    assert api.get(f"/recordings/{rid}/audio").content == body
    part = api.get(f"/recordings/{rid}/audio", headers={"Range": "bytes=10-19"})
    assert part.status_code == 206 and part.content == body[10:20]


def test_missing_things_give_404(api: Api) -> None:
    for path in ("/jobs/none", "/jobs/none/analysis", "/jobs/none/reviews", "/jobs/none/report", "/recordings/none/audio", "/nothing"):
        r = api.get(path)
        assert r.status_code == 404 and error(r)
    assert api.post("/jobs", json={"recording_id": "none"}).status_code == 404


# --- jobs ----------------------------------------------------------------------------------------------
def test_one_job_per_recording(api: Api) -> None:
    rid = api.upload().json()["recording_id"]
    a, b = (api.post("/jobs", json={"recording_id": rid}).json()["job_id"] for _ in range(2))
    assert a == b and api.get("/jobs").json()["total"] == 1


def test_missing_model_fails_without_a_result(api: Api) -> None:
    api.script.fail = ASRUnavailable("model not found")
    job = api.run("a.wav")
    state = api.get(f"/jobs/{job}").json()
    assert state["status"] == "failed" and state["error"]["code"] == "MODEL_UNAVAILABLE" and state["error"]["retryable"]
    r = api.get(f"/jobs/{job}/analysis")
    assert r.status_code == 409 and error(r)["code"] == "JOB_FAILED"
    assert api.get("/jobs").json()["items"][0]["overall_verdict"] == "PROCESSING_FAILED"
    assert api.get("/dashboard/summary").json()["totals"]["failed_jobs"] == 1
    api.script.fail = None
    assert api.post(f"/jobs/{job}/retry").status_code == 202
    assert api.wait(job)["status"] == "completed"
    assert api.post(f"/jobs/{job}/retry").status_code == 409


def test_a_crash_in_one_job_does_not_stop_the_next(api: Api) -> None:
    api.script.fail = RuntimeError("secret words from the transcript")
    job = api.run("a.wav")
    state = api.get(f"/jobs/{job}")
    assert state.json()["error"]["code"] == "INTERNAL_ERROR" and "secret" not in state.text
    api.script.fail = None
    assert api.get(f"/jobs/{api.run('b.wav')}").json()["status"] == "completed"


def test_filters_and_paging(api: Api) -> None:
    _, one = api.scenario("wrong_pn_readback", 1)
    _, two = api.scenario("previous_train", 2)
    page = api.get("/jobs", params={"verdict": "POTENTIAL_DEVIATION"}).json()
    assert {i["job_id"] for i in page["items"]} <= set(one) and page["total"] >= 1
    gate = api.analysis(two[0])["transactions"][0]["gate_id"]
    assert set(two) <= {i["job_id"] for i in api.get("/jobs", params={"gate_id": f"LC-{gate}"}).json()["items"]}
    assert len(api.get("/jobs", params={"limit": 1, "offset": 1}).json()["items"]) == 1
    assert api.get("/jobs", params={"limit": 0}).status_code == 422


def test_dates_outside_the_rules_are_explained(api: Api) -> None:
    old = api.upload("old.wav", station_code="A", recorded_at="2001-05-05T10:00:00+05:30")
    refused = api.post("/jobs", json={"recording_id": old.json()["recording_id"]})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "NO_RULE_PACK"
    assert api.upload("x.wav", recorded_at="0001-01-01T00:00:00+00:00").status_code == 400
    assert api.get("/dashboard/summary", params={"date_from": "9999-12-31", "date_to": "9999-12-31"}).status_code == 400


def test_rule_pack_cannot_be_chosen_by_hand(api: Api) -> None:
    rid = api.upload().json()["recording_id"]
    r = api.post("/jobs", json={"recording_id": rid, "rule_pack_version": "scor-default-0.1.0-draft"})
    assert r.status_code == 422 and error(r)["code"] == "RULE_PACK_NOT_IN_FORCE"


# --- human review -------------------------------------------------------------------------------------------
def test_correction_is_kept_apart_from_the_machine_result(api: Api) -> None:
    _, jobs = api.scenario("wrong_pn_readback")
    job = next(j for j in jobs if api.analysis(j)["overall_verdict"] == "POTENTIAL_DEVIATION")
    before = api.analysis(job)
    bad = next(r for r in before["rule_evaluations"] if r["status"] == "FAIL")
    t = before["transactions"][0]
    said = next(s for s in before["transcript_segments"] if s["action"] and "READBACK" in s["action"])
    target = next(
        e
        for e in api.service.store.rows("SELECT events FROM machine_results")[0]["events"] and json.loads(api.service.store.rows("SELECT events FROM machine_results")[0]["events"])
        if e["segment_id"] == said["segment_id"] and "pn" in e["slots"]
    )
    r = api.post(f"/jobs/{job}/reviews", json=REVIEW | {"decision": "CORRECT_FIELDS", "answers": [{"target_id": target["id"], "field": "pn", "value": t["master_pn"]}]})
    assert r.status_code == 201, r.text
    assert r.json()["machine_verdict_snapshot"] == "POTENTIAL_DEVIATION"
    after = api.analysis(job)
    for key in ("overall_verdict", "transactions", "rule_evaluations", "transcript_segments"):
        assert after[key] == before[key]  # the machine's record is untouched
    fixed = next(x for x in after["reviewed"]["rule_evaluations"] if x["rule_id"] == bad["rule_id"])
    assert fixed["status"] == "PASS" and after["review_status"] == "CORRECTED" and len(after["review_history"]) == 1


def test_field_correction_as_the_frontend_sends_it(api: Api) -> None:
    _, jobs = api.scenario("normal")
    t = api.analysis(jobs[0])["transactions"][0]
    fix = {"transaction_id": t["transaction_id"], "field_name": "train_number", "original_value": t["train_number"], "corrected_value": "99999", "reason": "misheard"}
    r = api.post(f"/jobs/{jobs[0]}/reviews", json=REVIEW | {"decision": "CORRECT_FIELDS", "field_corrections": [fix]})
    assert r.status_code == 201 and r.json()["field_corrections"][0]["corrected_value"] == "99999"

    def train_rule() -> dict[str, Any]:
        return next(x for x in api.analysis(jobs[0])["reviewed"]["rule_evaluations"] if x["rule_name"].startswith("Train number"))

    # One corrected number is not enough to accuse: the person must also have checked what it is compared with.
    asked = 0
    while (rule := train_rule())["status"] == "REVIEW_REQUIRED":
        asked += 1
        assert asked < 4 and rule["question"]["prompt"].startswith("Is this right and complete?")
        assert api.post(f"/jobs/{jobs[0]}/reviews", json=REVIEW | {"decision": "CORRECT_FIELDS", "answers": [rule["question"]["answers"]["yes"]]}).status_code == 201
    assert asked and rule["status"] == "FAIL"


@pytest.mark.parametrize("answer", [{"target_id": "nobody", "field": "pn", "value": "12"}, {"target_id": "nobody", "field": "speech", "value": "maybe"}, {"target_id": "x", "field": "train", "value": "abc"},
                                    {"target_id": "nobody", "field": "text", "value": "gate closed"}])  # fmt: skip
def test_unusable_corrections_are_refused_whole(api: Api, answer: dict[str, str]) -> None:
    _, jobs = api.scenario("normal")
    r = api.post(f"/jobs/{jobs[0]}/reviews", json=REVIEW | {"decision": "CORRECT_FIELDS", "answers": [answer]})
    assert r.status_code == 400 and error(r)["code"] == "INVALID_CORRECTION"
    assert api.get(f"/jobs/{jobs[0]}/reviews").json()["entries"] == []


def test_every_offered_answer_can_be_submitted(api: Api) -> None:
    """Whatever the system asks, the reply it offers must work."""
    asked = 0
    for n, kind in enumerate(("unlabelled_reply", "unclear_reply", "borderline_time", "partial_pn", "two_trains", "recording_ends")):
        for seed in (1, 2):
            _, jobs = api.scenario(kind, 100 * n + seed)
            for job in jobs:
                for r in api.analysis(job)["rule_evaluations"]:
                    for answer in (r["question"] or {"answers": {}})["answers"].values():
                        asked += 1
                        got = api.post(f"/jobs/{job}/reviews", json=REVIEW | {"decision": "CORRECT_FIELDS", "answers": [answer]})
                        assert got.status_code == 201, (kind, answer, got.text)
    assert asked >= 5


def test_review_needs_name_and_comment(api: Api) -> None:
    _, jobs = api.scenario("normal")
    r = api.post(f"/jobs/{jobs[0]}/reviews", json={"decision": "ACCEPT_AI", "reviewer_name": "", "comment": ""})
    assert r.status_code == 400 and error(r)["code"] == "INVALID_REQUEST"


# --- reports and summaries --------------------------------------------------------------------------------------
def test_reports(api: Api) -> None:
    _, jobs = api.scenario("late_pn")
    full = api.get(f"/jobs/{jobs[0]}/report").json()
    assert full["analysis"]["job_id"] == jobs[0] and full["audit_head"]
    table = list(csv.DictReader(io.StringIO(api.get(f"/jobs/{jobs[0]}/report?format=csv").text.lstrip("\ufeff"))))
    assert len(table) == len(full["analysis"]["rule_evaluations"]) and any(r["result"] == "POTENTIAL_EXCEPTION" for r in table)
    page = api.get(f"/jobs/{jobs[0]}/report?format=html")
    assert "SYNTHETIC DEMONSTRATION DATA" in page.text and "default-src 'none'" in page.headers["content-security-policy"]


def test_report_escapes_what_was_said(api: Api) -> None:
    from ai_engine.schema import Segment

    api.script.calls["x.wav"] = [Segment(id="s", recording_id="r", start=0, end=2, text="<script>alert(1)</script>", language="en")]
    job = api.run("x.wav")
    assert "<script>" not in api.get(f"/jobs/{job}/report?format=html").text


def test_spreadsheet_formulas_are_neutralised() -> None:
    assert [safe(x) for x in ("=1+1", "+1", "-1", "@a", "ok", None)] == ["'=1+1", "'+1", "'-1", "'@a", "ok", ""]


def test_summary_counts_by_day_and_gate(api: Api) -> None:
    from datetime import datetime

    from backend.api import IST

    s, jobs = api.scenario("late_pn")
    a = api.analysis(jobs[0])
    day = datetime.fromisoformat(a["recording"]["recorded_at"]).astimezone(IST).date().isoformat()
    full = api.get("/dashboard/summary", params={"date_from": day, "date_to": day}).json()
    assert full["totals"]["total_recordings"] == len(jobs) and full["totals"]["timing_deviations"] >= 1
    assert full["gate_breakdown"][0]["gate_id"] == s.turns[0].truth["gate"] and full["gate_breakdown"][0]["station_code"] == "TEST"
    assert api.get("/dashboard/summary", params={"date_from": "2020-01-01", "date_to": "2020-01-01"}).json()["totals"]["total_recordings"] == 0
    assert api.get("/dashboard/summary", params={"date_from": "1/2/2026"}).status_code == 400
    assert api.get("/reports/daily", params={"date": day}).text.count("\r\n") > 5


# --- silence between recordings ----------------------------------------------------------------------------------
def test_missing_reply_is_only_reported_when_all_calls_were_supplied(api: Api) -> None:
    from backend.present import iso

    s = build("no_gate_pn", 7, "te", "dev", "Xn")
    infos = api.script.add(s)
    job = api.run(infos[0].filename, at=infos[0].started_at)  # only the instruction call is uploaded
    assert api.analysis(job)["overall_verdict"] == "REVIEW_REQUIRED"
    until = iso(infos[0].started_at + 600)
    assert api.post("/stations/test/coverage", json={"complete_until": until, "declared_by": "Logger export clerk"}).status_code == 201
    if len(infos) == 1 or s.turns[-1].call == 0:
        assert api.analysis(job)["overall_verdict"] == "POTENTIAL_DEVIATION"


# --- protection -----------------------------------------------------------------------------------------------------
def test_locks_are_always_taken_in_the_same_order(api: Api) -> None:
    """A review saved while a new call was being judged could freeze both threads for good."""
    real, store_lock, wrong = api.service.judging, api.service.store._lock, []

    class Watched:
        def __enter__(self) -> None:
            if store_lock._is_owned() and not real._is_owned():  # type: ignore[attr-defined]
                wrong.append("judging lock requested inside a store transaction")
            real.acquire()

        def __exit__(self, *_: object) -> None:
            real.release()

    api.service.judging = Watched()  # type: ignore[assignment]
    job = api.scenario("wrong_pn_readback")[1][0]
    done = api.post(f"/jobs/{job}/reviews", json={"decision": "ESCALATE_SAFETY", "reviewer_name": "Test", "comment": "seen it"})
    declared = api.post("/stations/TEST/coverage", json={"complete_until": "2026-01-01T00:00:00+05:30", "declared_by": "Test"})
    assert (done.status_code, declared.status_code, wrong) == (201, 201, [])


def test_other_web_sites_cannot_use_the_api(api: Api) -> None:
    r = api.post("/jobs", json={"recording_id": "x"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and "access-control-allow-origin" not in r.headers
    assert api.get("/health", headers={"Host": "evil.example"}).status_code == 400
    assert api.get("/health", headers={"Origin": "http://localhost:5173"}).headers["access-control-allow-origin"] == "http://localhost:5173"


def test_roles_when_tokens_are_set(tmp_path) -> None:  # type: ignore[no-untyped-def]
    names = {"v" * 16: "viewer", "r" * 16: "reviewer", "a" * 16: "admin"}
    st = Settings(data_dir=tmp_path, tokens=names, webapp_dir=tmp_path / "none")
    with TestClient(create_app(st, Service(st, transcriber=Scripted()))) as http:

        def go(token: str | None, method: str, path: str, **kw):  # type: ignore[no-untyped-def]
            return http.request(method, "/api/v1" + path, headers={"Authorization": f"Bearer {token}"} if token else {}, **kw).status_code

        cover = {"json": {"complete_until": "2026-01-01T00:00:00Z", "declared_by": "clerk"}}
        assert go(None, "GET", "/jobs") == go("wrong" * 5, "GET", "/jobs") == 401
        assert go("v" * 16, "GET", "/jobs") == 200 and go("v" * 16, "POST", "/jobs", json={"recording_id": "x"}) == 403
        assert go("r" * 16, "POST", "/jobs", json={"recording_id": "x"}) == 404 and go("r" * 16, "POST", "/stations/X/coverage", **cover) == 403
        assert go("a" * 16, "POST", "/stations/X/coverage", **cover) == 201


def test_unsafe_configuration_is_refused(tmp_path) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ConfigError):
        Settings(data_dir=tmp_path, host="0.0.0.0")
    with pytest.raises(ConfigError, match="needs a name"):
        Settings(data_dir=tmp_path, host="0.0.0.0", tokens={"r" * 16: "reviewer"})
    Settings(data_dir=tmp_path, host="0.0.0.0", tokens={"r" * 16: "reviewer"}, people={"r" * 16: "A. Rao"})


def test_a_review_carries_the_name_of_the_token(api: Api) -> None:
    _, jobs = api.scenario("normal")
    api.service.settings = replace(api.service.settings, tokens={"r" * 16: "reviewer"}, people={"r" * 16: "A. Rao"})
    head = {"Authorization": "Bearer " + "r" * 16}
    body = {"decision": "ACCEPT_AI", "reviewer_name": "Somebody Else", "comment": "heard both calls"}
    assert api.post(f"/jobs/{jobs[0]}/reviews", json=body, headers=head).json()["reviewer_name"] == "A. Rao"
    assert api.get("/system/status", headers=head).json()["signed_in"] == {"name": "A. Rao", "role": "reviewer"}


def test_transcripts_stay_out_of_logs_and_audit(api: Api, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    s, jobs = api.scenario("normal")
    api.get(f"/jobs/{jobs[0]}/report?format=csv")
    audit = " ".join(r["detail"] for r in api.service.store.rows("SELECT detail FROM audit"))
    for t in s.turns:
        assert t.text not in caplog.text and t.text not in audit
        if "train" in t.truth:
            assert t.truth["train"] not in audit


def test_status_reports_real_state(api: Api) -> None:
    body = api.get("/system/status").json()
    states = {x["name"]: x["status"] for x in body["services"]}
    assert states["BHASHINI speech recognition"] == "NOT_CONFIGURED" and states["Audit log"] == "HEALTHY"
    assert body["rule_pack_version"].startswith("demo-")
    pack = api.get("/rule-packs").json()
    assert pack["active_version"] == pack["rule_packs"][0]["version"] and all(p["approval_status"] == "DRAFT_PENDING_RAILWAY_APPROVAL" for p in pack["rule_packs"])


def test_the_same_gate_number_at_two_stations_is_two_gates(api: Api) -> None:
    s = build("normal", 7, "te", "dev", "Xs")
    infos = api.script.add(s)
    for station in ("AAA", "BBB"):
        for i in infos:
            api.script.calls[f"{station}{i.filename}"] = api.script.calls[i.filename]
            api.run(f"{station}{i.filename}", station=station, at=i.started_at)
    found = api.get("/dashboard/summary").json()
    assert found["totals"]["gates_monitored"] == 2 and {r["station_code"] for r in found["gate_breakdown"]} == {"AAA", "BBB"}


def test_usual_language_of_a_station_is_used_when_none_is_chosen(api: Api) -> None:
    asked: list[str] = []
    hear = api.service._transcribe
    api.service._transcribe = lambda path, info, cfg, language, progress: (asked.append(language), hear(path, info, cfg, language, progress))[1]  # type: ignore[assignment]
    api.service.stations["TELUGU"] = {"gates": frozenset(), "line_gate": None, "pn_digits": (2,), "language": "te"}
    api.run("a.wav", station="TELUGU")
    api.run("b.wav", station="TELUGU", language_hint="hi")
    api.run("c.wav", station="ELSEWHERE")
    assert asked == ["te", "hi", "auto"]


def test_length_of_private_numbers_is_a_station_setting(api: Api) -> None:
    api.service.stations["THREE"] = {"gates": frozenset(), "line_gate": None, "pn_digits": (3,)}
    assert api.service.engine_config("THREE").extract.formats.pn == (3,) and api.service.engine_config("TEST").extract.formats.pn == (2,)


def test_gate_that_the_station_does_not_have_is_not_trusted(api: Api) -> None:
    s = build("wrong_pn_readback", 7, "te", "dev", "Xg")
    api.service.stations["TEST"] = {"gates": frozenset({"1"}), "line_gate": None, "pn_digits": (2,)}
    jobs = [api.run(i.filename, at=i.started_at) for i in api.script.add(s)]
    assert {api.analysis(j)["overall_verdict"] for j in jobs} == {"REVIEW_REQUIRED"}
