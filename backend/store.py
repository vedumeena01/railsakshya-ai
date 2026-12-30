"""SQLite storage. Machine results, reviews and the audit log can only be added to.

The audit log is a hash chain: each entry includes the hash of the one before it, so a later
edit, removal or reordering is detected by `verify_audit`. Someone with full control of the
machine could rebuild the whole chain, so the latest hash should also be kept elsewhere.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS recordings(
  id TEXT PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE, filename TEXT NOT NULL, content_type TEXT NOT NULL, suffix TEXT NOT NULL,
  size_bytes INTEGER NOT NULL, duration_s REAL, sample_rate INTEGER, channels INTEGER, station TEXT, gate_hint TEXT,
  language_hint TEXT NOT NULL, recorded_at REAL, data_origin TEXT NOT NULL, uploaded_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, recording_id TEXT NOT NULL REFERENCES recordings(id), status TEXT NOT NULL, stages TEXT NOT NULL,
  language TEXT NOT NULL, allow_fallback INTEGER NOT NULL DEFAULT 1, attempts INTEGER NOT NULL DEFAULT 0, error TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, created_at);
CREATE TABLE IF NOT EXISTS machine_results(
  id INTEGER PRIMARY KEY, job_id TEXT NOT NULL UNIQUE REFERENCES jobs(id), info TEXT NOT NULL, segments TEXT NOT NULL,
  events TEXT NOT NULL, provenance TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS evaluations(
  id INTEGER PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id), kind TEXT NOT NULL, verdict TEXT NOT NULL,
  transactions TEXT NOT NULL, unlinked TEXT NOT NULL, cause TEXT NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS evaluations_latest ON evaluations(job_id, kind, id);
CREATE TABLE IF NOT EXISTS reviews(
  id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id), decision TEXT NOT NULL, reviewer_name TEXT NOT NULL,
  reviewer_role TEXT, comment TEXT NOT NULL, machine_verdict TEXT NOT NULL, field_corrections TEXT NOT NULL,
  corrections TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS coverage(id INTEGER PRIMARY KEY, station TEXT NOT NULL, complete_until REAL NOT NULL, declared_by TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit(
  seq INTEGER PRIMARY KEY, at REAL NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, subject TEXT NOT NULL,
  detail TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
"""
APPEND_ONLY = ("machine_results", "evaluations", "reviews", "coverage", "audit")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _entry_hash(prev: str, at: float, actor: str, action: str, subject: str, detail: str) -> str:
    return hashlib.sha256(_dump([prev, at, actor, action, subject, detail]).encode()).hexdigest()


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.execute("PRAGMA synchronous=FULL")
            self._db.executescript(SCHEMA)
            for t in APPEND_ONLY:
                for verb in ("UPDATE", "DELETE"):
                    self._db.execute(f"CREATE TRIGGER IF NOT EXISTS {t}_no_{verb.lower()} BEFORE {verb} ON {t} BEGIN SELECT RAISE(ABORT, '{t} is append-only'); END")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """One transaction: everything inside is kept, or nothing."""
        with self._lock:
            if self._db.in_transaction:  # nested call joins the outer transaction
                yield self._db
                return
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def rows(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args)]

    def row(self, sql: str, *args: Any) -> dict[str, Any] | None:
        return next(iter(self.rows(sql, *args)), None)

    # --- audit ----------------------------------------------------------------------------
    def audit(self, actor: str, action: str, subject: str, **detail: Any) -> None:
        """Never pass transcripts or spoken numbers here: the log says what happened, not what was said."""
        with self.write() as db:
            last = db.execute("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
            prev, at, body = last["hash"] if last else "0" * 64, time.time(), _dump(detail)
            db.execute("INSERT INTO audit(at,actor,action,subject,detail,prev_hash,hash) VALUES(?,?,?,?,?,?,?)",
                       (at, actor, action, subject, body, prev, _entry_hash(prev, at, actor, action, subject, body)))  # fmt: skip

    def verify_audit(self) -> dict[str, Any]:
        prev, n = "0" * 64, 0
        for r in self.rows("SELECT * FROM audit ORDER BY seq"):
            n += 1
            if r["seq"] != n or r["prev_hash"] != prev or r["hash"] != _entry_hash(prev, r["at"], r["actor"], r["action"], r["subject"], r["detail"]):
                return {"intact": False, "entries": n, "first_bad_entry": r["seq"], "head": None}
            prev = r["hash"]
        return {"intact": True, "entries": n, "first_bad_entry": None, "head": prev if n else None}

    # --- recordings and jobs ----------------------------------------------------------------
    def add_recording(self, rec: dict[str, Any], actor: str) -> None:
        with self.write() as db:
            db.execute(f"INSERT INTO recordings({','.join(rec)}) VALUES({','.join('?' * len(rec))})", tuple(rec.values()))
            self.audit(actor, "recording.received", rec["id"], sha256=rec["sha256"], size_bytes=rec["size_bytes"], data_origin=rec["data_origin"])

    def add_job(self, recording_id: str, language: str, allow_fallback: bool, stages: list[dict[str, Any]], actor: str) -> str:
        job, now = new_id("JOB"), time.time()
        with self.write() as db:
            db.execute("INSERT INTO jobs(id,recording_id,status,stages,language,allow_fallback,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                       (job, recording_id, "queued", _dump(stages), language, int(allow_fallback), now, now))  # fmt: skip
            self.audit(actor, "job.queued", job, recording_id=recording_id)
        return job

    def set_job(self, job: str, **values: Any) -> None:
        values = {k: _dump(v) if isinstance(v, dict | list) else v for k, v in values.items()} | {"updated_at": time.time()}
        with self.write() as db:
            db.execute(f"UPDATE jobs SET {','.join(f'{k}=?' for k in values)} WHERE id=?", (*values.values(), job))

    def claim_job(self) -> dict[str, Any] | None:
        with self.write() as db:
            r = db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if r is None:
                return None
            db.execute("UPDATE jobs SET status='processing', attempts=attempts+1, error=NULL, updated_at=? WHERE id=?", (time.time(), r["id"]))
            return dict(r) | {"attempts": r["attempts"] + 1}

    def recover(self, max_attempts: int) -> tuple[int, int]:
        """After a crash or power cut: interrupted jobs run again, unless they keep failing."""
        again = lost = 0
        with self.write():
            for r in self.rows("SELECT * FROM jobs WHERE status='processing'"):
                if r["attempts"] >= max_attempts:
                    lost += 1
                    self.set_job(r["id"], status="failed", error={"code": "INTERRUPTED", "message": "Processing was interrupted repeatedly.", "retryable": True, "failed_stage": None})
                    self.audit("system", "job.failed", r["id"], code="INTERRUPTED")
                else:
                    again += 1
                    self.set_job(r["id"], status="queued")
                    self.audit("system", "job.recovered", r["id"], attempts=r["attempts"])
        return again, lost

    # --- results ------------------------------------------------------------------------------
    def add_machine_result(self, job: str, info: str, segments: str, events: str, provenance: dict[str, Any]) -> None:
        with self.write() as db:
            db.execute("INSERT INTO machine_results(job_id,info,segments,events,provenance,created_at) VALUES(?,?,?,?,?,?)", (job, info, segments, events, _dump(provenance), time.time()))
            self.audit("system", "job.analysed", job, segments_sha256=hashlib.sha256(segments.encode()).hexdigest(), events_sha256=hashlib.sha256(events.encode()).hexdigest())

    def latest_evaluation(self, job: str, kind: str) -> dict[str, Any] | None:
        return self.row("SELECT * FROM evaluations WHERE job_id=? AND kind=? ORDER BY id DESC LIMIT 1", job, kind)

    def add_evaluation(self, job: str, kind: str, verdict: str, transactions: str, unlinked: list[str], cause: str) -> bool:
        """Stores a new version only when something changed. Older versions stay readable."""
        last = self.latest_evaluation(job, kind)
        if last and last["transactions"] == transactions and last["verdict"] == verdict and last["unlinked"] == _dump(unlinked):
            return False
        with self.write() as db:
            db.execute("INSERT INTO evaluations(job_id,kind,verdict,transactions,unlinked,cause,created_at) VALUES(?,?,?,?,?,?,?)",
                       (job, kind, verdict, transactions, _dump(unlinked), cause, time.time()))  # fmt: skip
            self.audit("system", f"evaluation.{kind}", job, verdict=verdict, cause=cause, sha256=hashlib.sha256(transactions.encode()).hexdigest())
        return True

    def add_review(self, r: dict[str, Any]) -> None:
        with self.write() as db:
            db.execute(f"INSERT INTO reviews({','.join(r)}) VALUES({','.join('?' * len(r))})", tuple(_dump(v) if isinstance(v, list) else v for v in r.values()))
            self.audit(r["reviewer_name"], "review.added", r["job_id"], review_id=r["id"], decision=r["decision"], corrections=len(r["corrections"]))
