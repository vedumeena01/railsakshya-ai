"""What must survive crashes, power cuts and tampering."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest

from backend.config import ConfigError, Settings, _tokens, load_env_file
from backend.service import Service, blank_stages
from backend.store import APPEND_ONLY, Store
from tests.conftest import Scripted

REC = {"id": "REC-1", "sha256": "ab", "filename": "a.wav", "content_type": "audio/wav", "suffix": ".wav", "size_bytes": 1, "duration_s": 1.0, "sample_rate": 8000, "channels": 1, "station": None, "gate_hint": None,
       "language_hint": "auto", "recorded_at": None, "data_origin": "LOCAL_TEST", "uploaded_at": 1.0}  # fmt: skip


@pytest.fixture
def store(tmp_path: Path) -> Store:
    s = Store(tmp_path / "t.db")
    s.add_recording(REC, "tester")
    return s


def test_history_cannot_be_edited_or_deleted(store: Store) -> None:
    job = store.add_job("REC-1", "te", True, blank_stages(), "tester")
    store.add_machine_result(job, "{}", "[]", "[]", {})
    store.add_evaluation(job, "machine", "COMPLIANT", "[]", [], "test")
    store.add_review(
        {
            "id": "R",
            "job_id": job,
            "decision": "ACCEPT_AI",
            "reviewer_name": "x",
            "reviewer_role": None,
            "comment": "c",
            "machine_verdict": "COMPLIANT",
            "field_corrections": [],
            "corrections": [],
            "created_at": 1.0,
        }
    )
    with store.write() as db:
        db.execute("INSERT INTO coverage(station,complete_until,declared_by,created_at) VALUES('S',1,'x',1)")
    for table in APPEND_ONLY:
        column = store.rows(f"PRAGMA table_info({table})")[1]["name"]
        for sql in (f"DELETE FROM {table}", f"UPDATE {table} SET {column}={column}"):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"), store.write() as db:
                db.execute(sql)


def test_audit_chain_notices_every_kind_of_tampering(tmp_path: Path) -> None:
    for attack in ("UPDATE audit SET detail='{}' WHERE seq=3", "DELETE FROM audit WHERE seq=3", "UPDATE audit SET actor='someone' WHERE seq=1"):
        path = tmp_path / f"{abs(hash(attack))}.db"
        s = Store(path)
        for i in range(6):
            s.audit("tester", "action", str(i), n=i)
        assert s.verify_audit()["intact"] and s.verify_audit()["entries"] == 6
        s.close()
        raw = sqlite3.connect(path)  # an attacker with the file removes the guards first
        raw.executescript("DROP TRIGGER audit_no_update; DROP TRIGGER audit_no_delete;" + attack)
        raw.close()
        assert not Store(path).verify_audit()["intact"], attack


def test_failed_transaction_leaves_nothing_behind(store: Store) -> None:
    before = store.verify_audit()["entries"]
    with pytest.raises(RuntimeError), store.write():
        store.add_job("REC-1", "te", True, blank_stages(), "tester")
        raise RuntimeError
    assert store.rows("SELECT * FROM jobs") == [] and store.verify_audit()["entries"] == before


def test_unchanged_evaluation_is_not_stored_again(store: Store) -> None:
    job = store.add_job("REC-1", "te", True, blank_stages(), "tester")
    assert store.add_evaluation(job, "machine", "COMPLIANT", "[]", [], "a")
    assert not store.add_evaluation(job, "machine", "COMPLIANT", "[]", [], "b")
    assert store.add_evaluation(job, "machine", "REVIEW_REQUIRED", "[]", [], "c")
    assert len(store.rows("SELECT * FROM evaluations")) == 2


def test_two_workers_never_take_the_same_job(store: Store) -> None:
    for _ in range(20):
        store.add_job("REC-1", "te", True, blank_stages(), "tester")
    taken: list[str] = []

    def work() -> None:
        while job := store.claim_job():
            taken.append(job["id"])

    threads = [threading.Thread(target=work) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(taken) == len(set(taken)) == 20


def test_job_interrupted_by_a_killed_process_runs_again(tmp_path: Path) -> None:
    """A separate process claims a job and is killed in the middle of it, as in a power cut."""
    code = textwrap.dedent("""
        import os, sys
        from pathlib import Path
        from backend.service import blank_stages
        from backend.store import Store
        from tests.test_storage import REC
        s = Store(Path(sys.argv[1])); s.add_recording(REC, "t"); s.add_job("REC-1", "te", True, blank_stages(), "t"); s.claim_job()
        os._exit(9)
    """)
    settings = Settings(data_dir=tmp_path, webapp_dir=tmp_path / "none")
    assert subprocess.run([sys.executable, "-c", code, str(settings.database)], cwd=Path(__file__).parents[1], check=False).returncode == 9
    script = Scripted()
    service = Service(settings, transcriber=script)
    assert service.store.row("SELECT status FROM jobs")["status"] == "processing"  # type: ignore[index]
    service.start()
    try:
        for _ in range(500):
            if service.store.row("SELECT status FROM jobs WHERE status='completed'"):
                break
            threading.Event().wait(0.01)
        row = service.store.row("SELECT * FROM jobs")
        assert row and row["status"] == "completed" and row["attempts"] == 2 and script.seen == ["a.wav"]
        assert service.store.verify_audit()["intact"]
    finally:
        service.stop()


def test_job_that_always_crashes_the_machine_is_given_up(store: Store) -> None:
    job = store.add_job("REC-1", "te", True, blank_stages(), "tester")
    for n in range(1, 4):
        assert (store.claim_job() or {})["attempts"] == n
        store.recover(3)
    row = store.row("SELECT * FROM jobs WHERE id=?", job)
    assert row and row["status"] == "failed" and "INTERRUPTED" in row["error"]


def test_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / ".env"
    f.write_text('# note\nRS_TEST_A = "one"\nRS_TEST_B=\nRS_TEST_C=file\n', "utf-8")
    monkeypatch.setenv("RS_TEST_C", "shell")
    monkeypatch.delenv("RS_TEST_A", raising=False)
    load_env_file(f)
    assert os.environ.pop("RS_TEST_A") == "one" and "RS_TEST_B" not in os.environ and os.environ["RS_TEST_C"] == "shell"


@pytest.mark.parametrize("raw", ["viewer:short", "king:" + "a" * 20, "a" * 30, "admin:A:" + "a" * 20, "admin:A. Rao:x:" + "a" * 20])
def test_weak_or_unknown_tokens_are_refused(raw: str) -> None:
    with pytest.raises(ConfigError):
        _tokens(raw)


def test_a_token_can_carry_a_name() -> None:
    assert _tokens(f"reviewer:A. Rao:{'r' * 16}, viewer:{'v' * 16}") == ({"r" * 16: "reviewer", "v" * 16: "viewer"}, {"r" * 16: "A. Rao"})
