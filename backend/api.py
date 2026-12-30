"""HTTP API v1. Run with `python -m backend`. Listens on this computer only unless configured otherwise."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import sqlite3
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.exceptions import HTTPException

from ai_engine import audio as audio_io

from . import contract as c
from . import present, report
from .config import LOOPBACK, ROLES, Settings
from .service import NEARBY_S, Service, blank_stages
from .store import new_id

API_VERSION = "1.1.0"
IST = timezone(timedelta(hours=5, minutes=30))
MEDIA = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".flac": "audio/flac", ".ogg": "audio/ogg", ".m4a": "audio/mp4"}
JOBS_SQL = "SELECT j.*, r.filename, r.station, r.duration_s, r.data_origin, r.recorded_at, r.uploaded_at FROM jobs j JOIN recordings r ON r.id=j.recording_id"
# The browser itself refuses to contact any other server from these pages.
PAGE_POLICY = "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
log = logging.getLogger("railsakshya")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, retryable: bool = False, **details: Any) -> None:
        super().__init__(message)
        self.status, self.body = status, c.ErrorBody(code=code, message=message, retryable=retryable, details=details)


def _error(request: Request, status: int, body: c.ErrorBody) -> JSONResponse:
    body.request_id = getattr(request.state, "request_id", None)
    return JSONResponse(c.ErrorEnvelope(error=body).model_dump(), status)


def service_of(request: Request) -> Service:
    return request.app.state.service  # type: ignore[no-any-return]


Svc = Annotated[Service, Depends(service_of)]


def needs(role: str) -> Callable[[Request], str]:
    """Roles apply only when tokens are configured. On a single computer without tokens, the user is trusted.
    Returns who is asking, for the log. A name that belongs to the token is also kept in request.state.person."""

    def check(request: Request) -> str:
        settings = service_of(request).settings
        tokens, request.state.person, request.state.role = settings.tokens, None, None
        if not tokens:
            return "local"
        scheme, _, given = request.headers.get("authorization", "").partition(" ")
        digest = hashlib.sha256(given.encode()).digest()
        token = next((t for t in tokens if hashlib.sha256(t.encode()).digest() == digest), None) if scheme.lower() == "bearer" else None
        if token is None:
            raise ApiError(401, "UNAUTHENTICATED", "A valid access token is needed.")
        found, name = tokens[token], settings.people.get(token)
        if ROLES.index(found) < ROLES.index(role):
            raise ApiError(403, "FORBIDDEN", f"This needs the {role} role.")
        request.state.person, request.state.role = name, found
        return f"{name} ({found})" if name else found

    return check


Viewer = Annotated[str, Depends(needs("viewer"))]
Reviewer = Annotated[str, Depends(needs("reviewer"))]
Admin = Annotated[str, Depends(needs("admin"))]
ERRORS: dict[int | str, dict[str, Any]] = {n: {"model": c.ErrorEnvelope} for n in (400, 401, 403, 404, 409, 413, 415, 422)}
router = APIRouter(prefix="/api/v1", responses={k: ERRORS[k] for k in (401, 403)})


def moment(text: str, name: str) -> float:
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        raise ApiError(400, "INVALID_TIME", f"{name} must look like 2026-12-30T14:05:00+05:30.") from None
    if t.tzinfo is None:
        raise ApiError(400, "INVALID_TIME", f"{name} needs a time zone, for example +05:30.")
    if not 1990 <= t.year <= 2100:
        raise ApiError(400, "INVALID_TIME", f"{name} has an impossible year.")
    return t.timestamp()


def day_range(first: str | None, last: str | None) -> tuple[float, float]:
    """Whole days in Indian time."""
    try:
        a = datetime.strptime(first, "%Y-%m-%d").replace(tzinfo=IST).timestamp() if first else 0.0
        b = (datetime.strptime(last, "%Y-%m-%d").replace(tzinfo=IST) + timedelta(days=1)).timestamp() if last else 1e12
    except (ValueError, OverflowError, OSError):
        raise ApiError(400, "INVALID_DATE", "Dates must look like 2026-12-30.") from None
    return a, b


def job_or_404(s: Service, job_id: str) -> dict[str, Any]:
    if job := s.store.row(f"{JOBS_SQL} WHERE j.id=?", job_id):
        return job
    raise ApiError(404, "JOB_NOT_FOUND", "There is no job with this id.")


def finished(s: Service, job_id: str) -> dict[str, Any]:
    job = job_or_404(s, job_id)
    if job["status"] != "completed":
        failed = job["status"] == "failed"
        raise ApiError(409, "JOB_FAILED" if failed else "JOB_NOT_COMPLETED", "The analysis failed, so there is no result." if failed else "The analysis is not finished yet.", True, job_status=job["status"])
    return job


# --- system -------------------------------------------------------------------------------------
@router.get("/health")
def health(s: Svc) -> c.Health:
    ok = s.running() and s.local_asr.available()[0] and s.voices_available()[0]
    return c.Health(status="ok" if ok else "degraded", api_version=API_VERSION, timestamp=present.now())


@router.get("/system/status")
def system_status(s: Svc, _: Viewer, request: Request) -> c.SystemStatus:
    def state(name: str, ok: bool, why: str, otherwise: Any = "UNAVAILABLE") -> c.ServiceState:
        return c.ServiceState(name=name, status="HEALTHY" if ok else otherwise, detail=why)

    local, english, cloud, voices = s.local_asr.available(), s.english_asr.available(), s.bhashini.available(), s.voices_available()
    audit = s.store.verify_audit()
    failed = s.store.rows(f"{JOBS_SQL} WHERE j.status='failed' ORDER BY j.updated_at DESC LIMIT 5")
    errors = [(j, present.job_status(j).error) for j in failed]
    return c.SystemStatus(
        api_version=API_VERSION, rule_pack_version=present.rule_pack(s.active_pack(None)).version, checked_at=present.now(),
        signed_in=c.SignedIn(name=request.state.person, role=request.state.role) if request.state.role else None,
        services=[
            state("Analysis worker", s.running(), "running" if s.running() else "stopped: restart the backend"), state("Telugu and Hindi speech recognition (offline)", *local),
            state("English speech recognition (offline)", *english, "DEGRADED"), state("BHASHINI speech recognition", *cloud, "NOT_CONFIGURED"), state("Speech and speaker detection", *voices, "DEGRADED"),
            state("Rule engine", True, f"{len(s.packs)} demonstration rule pack(s) loaded; none approved by a railway authority"),
            state("Audit log", audit["intact"], f"{audit['entries']} entries, chain intact" if audit["intact"] else f"chain broken at entry {audit['first_bad_entry']}"),
        ],
        models=[c.ModelState(role=role, provider=p.name, model_id=p.model, loaded=ok, license=lic) for role, p, (ok, _), lic in
                (("ASR te, hi", s.local_asr, local, "MIT"), ("ASR en", s.english_asr, english, "MIT" if "whisper" in s.english_asr.name else "Apache-2.0"))],
        recent_errors=[c.RecentError(timestamp=present.iso(j["updated_at"]) or "", component=e.failed_stage or "worker", message=e.message,
                                     recovery_hint="Retry the job." if e.retryable else "Upload a readable recording.") for j, e in errors if e],
    )  # fmt: skip


@router.get("/rule-packs")
def rule_packs(s: Svc, _: Viewer) -> c.RulePackList:
    active = present.rule_pack(s.active_pack(None))
    return c.RulePackList(active_version=active.version, rule_packs=sorted((present.rule_pack(p) for p in s.packs), key=lambda p: p.version != active.version))


@router.get("/audit/verify")
def audit_verify(s: Svc, _: Viewer) -> c.AuditState:
    return c.AuditState(**s.store.verify_audit())


# --- recordings -----------------------------------------------------------------------------------
@router.post("/recordings", status_code=201, responses={k: ERRORS[k] for k in (400, 409, 413, 415)})
def upload(
    s: Svc, role: Reviewer, file: Annotated[UploadFile, File()], station_code: Annotated[str | None, Form(max_length=20, pattern=r"^[A-Za-z0-9 _-]*$")] = None,
    gate_id_hint: Annotated[str | None, Form(max_length=20, pattern=r"^[A-Za-z0-9 _/-]*$")] = None, language_hint: Annotated[c.Language, Form()] = "auto",
    recorded_at: Annotated[str | None, Form(max_length=40)] = None, data_origin: Annotated[c.Origin, Form()] = "LOCAL_TEST",
) -> c.Recording:  # fmt: skip
    name = re.sub(r"[\x00-\x1f\x7f]", "", re.split(r"[\\/]", file.filename or "")[-1])[-150:] or "recording"
    suffix = os.path.splitext(name)[1].lower()
    if suffix not in MEDIA:
        raise ApiError(415, "UNSUPPORTED_MEDIA_TYPE", "Upload a WAV, MP3, FLAC, OGG or M4A file.", allowed_extensions=sorted(MEDIA))
    when = moment(recorded_at, "recorded_at") if recorded_at else None
    if when is not None and when > time.time() + 300:
        raise ApiError(400, "INVALID_TIME", "recorded_at is in the future.")
    limit, rid = s.settings.max_upload_mb * 1024 * 1024, new_id("REC")
    s.settings.recordings_dir.mkdir(parents=True, exist_ok=True)
    part, final = s.settings.recordings_dir / f"{rid}.part{suffix}", s.settings.recordings_dir / f"{rid}{suffix}"
    try:
        size, sha = 0, hashlib.sha256()
        with part.open("wb") as out:
            while block := file.file.read(1 << 20):
                size += len(block)
                if size > limit:
                    raise ApiError(413, "FILE_TOO_LARGE", f"The limit is {s.settings.max_upload_mb} MB.", limit_bytes=limit)
                sha.update(block)
                out.write(block)
        _refuse_duplicate(s, sha.hexdigest())
        try:
            heard = audio_io.load(part)
        except audio_io.AudioError as e:
            raise ApiError(400, "AUDIO_UNREADABLE", f"This recording cannot be used: {e}.") from None
        rec = {"id": rid, "sha256": sha.hexdigest(), "filename": name, "content_type": MEDIA[suffix], "suffix": suffix, "size_bytes": size, "duration_s": round(heard.duration, 3), "sample_rate": heard.sample_rate,
               "channels": heard.samples.shape[0], "station": (station_code or "").strip().upper() or None, "gate_hint": (gate_id_hint or "").strip() or None, "language_hint": language_hint, "recorded_at": when,
               "data_origin": data_origin, "uploaded_at": time.time()}  # fmt: skip
        part.replace(final)
        try:
            s.store.add_recording(rec, role)
        except sqlite3.IntegrityError:  # the same file arrived twice at once
            final.unlink(missing_ok=True)
            _refuse_duplicate(s, rec["sha256"])
            raise
    finally:
        part.unlink(missing_ok=True)
    return present.recording(rec)


def _refuse_duplicate(s: Service, sha: str) -> None:
    if old := s.store.row("SELECT r.id, j.id AS job_id FROM recordings r LEFT JOIN jobs j ON j.recording_id=r.id WHERE r.sha256=?", sha):
        raise ApiError(409, "DUPLICATE_RECORDING", "This exact recording was already uploaded, so it is not counted twice.", duplicate_of=old["id"], job_id=old["job_id"])


@router.get("/recordings/{recording_id}/audio", response_class=FileResponse, responses={404: ERRORS[404]})
def stream(s: Svc, _: Viewer, recording_id: str) -> FileResponse:
    rec = s.store.row("SELECT * FROM recordings WHERE id=?", recording_id)
    if rec is None or not s.path_of(rec).exists():
        raise ApiError(404, "RECORDING_NOT_FOUND", "There is no such recording, or its file is gone.")
    return FileResponse(s.path_of(rec), media_type=rec["content_type"], headers={"Accept-Ranges": "bytes", "Cache-Control": "private, no-store"})


# --- jobs -------------------------------------------------------------------------------------------
@router.get("/jobs", responses={400: ERRORS[400]})
def jobs(
    s: Svc, _: Viewer, status: c.JobState | None = None, verdict: c.Verdict | None = None, gate_id: Annotated[str | None, Query(max_length=20)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
) -> c.JobPage:  # fmt: skip
    where, args = (" WHERE j.status=?", [status]) if status else ("", [])
    order = f"{where} ORDER BY j.created_at DESC, j.id"
    if verdict is None and gate_id is None:
        total = (s.store.row(f"SELECT COUNT(*) AS n FROM jobs j{where}", *args) or {"n": 0})["n"]
        return c.JobPage(items=[present.summary(s, j) for j in s.store.rows(f"{JOBS_SQL}{order} LIMIT ? OFFSET ?", *args, limit, offset)], total=total, limit=limit, offset=offset)
    gate = re.sub(r"^LC[\s-]*", "", gate_id, flags=re.I) if gate_id else None
    items = [i for i in (present.summary(s, j) for j in s.store.rows(JOBS_SQL + order, *args)) if (verdict is None or i.overall_verdict == verdict) and (gate is None or gate in i.gate_ids)]
    return c.JobPage(items=items[offset : offset + limit], total=len(items), limit=limit, offset=offset)


@router.post("/jobs", status_code=202, responses={k: ERRORS[k] for k in (404, 422)})
def create_job(s: Svc, role: Reviewer, body: c.JobCreate) -> c.JobStatus:
    rec = s.store.row("SELECT * FROM recordings WHERE id=?", body.recording_id)
    if rec is None:
        raise ApiError(404, "RECORDING_NOT_FOUND", "There is no recording with this id.")
    try:
        due = present.rule_pack(s.active_pack(rec["recorded_at"])).version
    except LookupError as e:
        raise ApiError(422, "NO_RULE_PACK", f"This recording cannot be judged: {e}. Add the rules of that time to config/rulepacks.") from None
    if body.rule_pack_version not in (None, due):
        raise ApiError(422, "RULE_PACK_NOT_IN_FORCE", f"The pack in force on the day of this recording is {due}. Packs are chosen by date, not by hand.", in_force=due)
    with s.store.write():  # one job per recording: asking twice returns the same one
        old = s.store.row("SELECT * FROM jobs WHERE recording_id=?", rec["id"])
        if old is None:
            job = s.store.add_job(rec["id"], body.language_hint if body.language_hint != "auto" else rec["language_hint"], body.enable_offline_fallback, blank_stages(), role)
        else:
            job = old["id"]
            if old["status"] == "failed":
                s.store.set_job(job, status="queued", error=None, attempts=0, stages=blank_stages(), language=body.language_hint if body.language_hint != "auto" else rec["language_hint"], allow_fallback=int(body.enable_offline_fallback))
                s.store.audit(role, "job.retried", job)
    s.wake()
    return present.job_status(job_or_404(s, job))


@router.get("/jobs/{job_id}", responses={404: ERRORS[404]})
def job_status(s: Svc, _: Viewer, job_id: str) -> c.JobStatus:
    return present.job_status(job_or_404(s, job_id))


@router.post("/jobs/{job_id}/retry", status_code=202, responses={k: ERRORS[k] for k in (404, 409)})
def retry(s: Svc, role: Reviewer, job_id: str) -> c.JobStatus:
    with s.store.write():
        if job_or_404(s, job_id)["status"] != "failed":
            raise ApiError(409, "JOB_NOT_FAILED", "Only a failed job can be retried.")
        s.store.set_job(job_id, status="queued", error=None, attempts=0, stages=blank_stages())
        s.store.audit(role, "job.retried", job_id)
    s.wake()
    return present.job_status(job_or_404(s, job_id))


@router.get("/jobs/{job_id}/analysis", responses={k: ERRORS[k] for k in (404, 409)})
def analysis(s: Svc, _: Viewer, job_id: str) -> c.Analysis:
    return present.Presenter(s, finished(s, job_id)).analysis()


@router.get("/jobs/{job_id}/reviews", responses={404: ERRORS[404]})
def reviews(s: Svc, _: Viewer, job_id: str) -> c.ReviewList:
    job_or_404(s, job_id)
    return c.ReviewList(job_id=job_id, entries=[present.review(r) for r in s.store.rows("SELECT * FROM reviews WHERE job_id=? ORDER BY created_at", job_id)])


@router.post("/jobs/{job_id}/reviews", status_code=201, responses={k: ERRORS[k] for k in (400, 404, 409)})
def add_review(s: Svc, _: Reviewer, job_id: str, body: c.ReviewCreate, request: Request) -> c.Review:
    """With a named access token, the review carries that name, whatever name was sent."""
    job = finished(s, job_id)
    body.reviewer_name = request.state.person or body.reviewer_name
    if body.decision == "CORRECT_FIELDS" and not (body.field_corrections or body.answers):
        raise ApiError(400, "NOTHING_TO_CORRECT", "Give at least one corrected field or answer.")
    try:
        rid = s.review(job, body.model_dump())
    except ValueError as e:
        raise ApiError(400, "INVALID_CORRECTION", f"Nothing was saved: {e}.") from None
    row = s.store.row("SELECT * FROM reviews WHERE id=?", rid)
    assert row is not None
    return present.review(row)


@router.get("/jobs/{job_id}/report", response_model=c.ReportExport, responses={k: ERRORS[k] for k in (404, 409)})
def job_report(s: Svc, role: Viewer, job_id: str, format: Literal["json", "csv", "html"] = "json") -> Any:
    a = present.Presenter(s, finished(s, job_id)).analysis()
    s.store.audit(role, "report.exported", job_id, format=format)
    out = c.ReportExport(report_id=new_id("RPT"), generated_at=present.now(), data_origin=a.data_origin, disclaimer=a.disclaimer, analysis=a, audit_head=s.store.verify_audit()["head"])
    if format == "json":
        return out
    if format == "html":
        return Response(report.to_html(out), media_type="text/html; charset=utf-8", headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})
    return Response(report.to_csv(report.csv_rows(a)), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{job_id}.csv"'})


# --- summaries ----------------------------------------------------------------------------------------
def _between(s: Service, first: str | None, last: str | None) -> list[dict[str, Any]]:
    return s.store.rows(f"{JOBS_SQL} WHERE COALESCE(r.recorded_at, r.uploaded_at) >= ? AND COALESCE(r.recorded_at, r.uploaded_at) < ? ORDER BY COALESCE(r.recorded_at, r.uploaded_at)", *day_range(first, last))


@router.get("/dashboard/summary", responses={400: ERRORS[400]})
def dashboard(s: Svc, _: Viewer, date_from: str | None = None, date_to: str | None = None, gate_id: Annotated[str | None, Query(max_length=20)] = None) -> c.Dashboard:
    return present.dashboard(s, _between(s, date_from, date_to), re.sub(r"^LC[\s-]*", "", gate_id, flags=re.I) if gate_id else None)


@router.get("/reports/daily", response_class=Response, responses={400: ERRORS[400]})
def daily(s: Svc, role: Viewer, date: str) -> Response:
    """Added: every rule result of one day (Indian time), as CSV."""
    rows = [r for j in _between(s, date, date) if j["status"] == "completed" for r in report.csv_rows(present.Presenter(s, j).analysis())]
    s.store.audit(role, "report.daily", date, rows=len(rows))
    return Response(report.to_csv(rows), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="railsakshya-{date}.csv"'})


@router.post("/stations/{station_code}/coverage", status_code=201, responses={400: ERRORS[400]})
def declare_coverage(s: Svc, role: Admin, station_code: str, body: c.CoverageCreate, request: Request) -> c.Coverage:
    """Added: state that every call of a station up to a time was supplied, so that silence means something."""
    until, station = moment(body.complete_until, "complete_until"), station_code.strip().upper()
    if until > time.time():
        raise ApiError(400, "INVALID_TIME", "complete_until is in the future.")
    body.declared_by = request.state.person or body.declared_by
    with s.judging, s.store.write() as db:
        before = s.store.row("SELECT complete_until FROM coverage WHERE station=? ORDER BY id DESC LIMIT 1", station)
        old = before["complete_until"] if before else None
        db.execute("INSERT INTO coverage(station,complete_until,declared_by,created_at) VALUES(?,?,?,?)", (station, until, body.declared_by, time.time()))
        s.store.audit(role, "coverage.declared", station, until=until, declared_by=body.declared_by)
        # Calls well before both the old and the new time were already covered, and stay so.
        first, last = (0.0, until) if old is None else (min(old, until) - NEARBY_S, max(old, until))
        ids = s.store.rows("SELECT r.id FROM recordings r JOIN jobs j ON j.recording_id=r.id JOIN machine_results m ON m.job_id=j.id WHERE r.station=? AND r.recorded_at BETWEEN ? AND ?", station, first, last)
        s.evaluate([r["id"] for r in ids], "coverage declared")
    return c.Coverage(station_code=station, complete_until=present.iso(until) or "", declared_by=body.declared_by)


# --- application ----------------------------------------------------------------------------------------
def create_app(settings: Settings | None = None, service: Service | None = None) -> FastAPI:
    settings = settings or (service.settings if service else Settings.from_env())

    @asynccontextmanager
    async def life(app: FastAPI) -> AsyncIterator[None]:
        app.state.service = service or Service(settings)
        app.state.service.start()
        yield
        app.state.service.stop()

    # The interactive docs page would load scripts from a public CDN; contracts/openapi.yaml serves instead.
    app = FastAPI(docs_url=None, redoc_url=None, title="RailSakshya AI", version=API_VERSION, lifespan=life, description=present.DISCLAIMER)
    hosts = LOOPBACK | {settings.host, "testserver"}

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        request.state.request_id = new_id("req")
        host = urlsplit(f"//{request.headers.get('host', '')}").hostname or ""
        origin = request.headers.get("origin")
        # Without tokens, only pages of this computer may use the API: this stops other web sites from
        # reaching it through the user's browser (DNS rebinding and cross-site form posts).
        if not settings.tokens and host not in hosts:
            return _error(request, 400, c.ErrorBody(code="HOST_NOT_ALLOWED", message="This API answers only on this computer.", retryable=False))
        if request.method == "POST" and origin and origin not in settings.origins and urlsplit(origin).netloc != request.headers.get("host"):
            return _error(request, 403, c.ErrorBody(code="ORIGIN_NOT_ALLOWED", message="Requests from this web page are not allowed.", retryable=False))
        size = request.headers.get("content-length", "0")
        if size.isdigit() and int(size) > (settings.max_upload_mb + 1) * 1024 * 1024:
            return _error(request, 413, c.ErrorBody(code="FILE_TOO_LARGE", message=f"The limit is {settings.max_upload_mb} MB.", retryable=False))
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers.setdefault("Content-Security-Policy", PAGE_POLICY)
        return response

    app.add_middleware(CORSMiddleware, allow_origins=list(settings.origins), allow_methods=["GET", "POST"], allow_headers=["authorization", "content-type"], expose_headers=["X-Request-ID"])

    @app.exception_handler(ApiError)
    async def known(request: Request, e: ApiError) -> JSONResponse:
        return _error(request, e.status, e.body)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, e: RequestValidationError) -> JSONResponse:
        problems = [{"field": ".".join(str(p) for p in x["loc"][1:]), "problem": x["msg"]} for x in e.errors()]  # never the value itself
        return _error(
            request, 422 if request.url.path.endswith("/jobs") else 400, c.ErrorBody(code="INVALID_REQUEST", message="Some values are missing or not valid.", retryable=False, details={"problems": problems})
        )

    @app.exception_handler(HTTPException)
    async def plain(request: Request, e: HTTPException) -> JSONResponse:
        return _error(request, e.status_code, c.ErrorBody(code=f"HTTP_{e.status_code}", message=str(e.detail), retryable=e.status_code >= 500))

    @app.exception_handler(Exception)
    async def unexpected(request: Request, e: Exception) -> JSONResponse:
        log.error("request %s failed: %s", getattr(request.state, "request_id", "?"), type(e).__name__, exc_info=log.isEnabledFor(logging.DEBUG))
        return _error(request, 500, c.ErrorBody(code="INTERNAL_ERROR", message="Something went wrong in the backend. Nothing was changed.", retryable=True))

    app.include_router(router)
    web = settings.webapp_dir
    if (web / "index.html").exists():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=web, html=True), name="webapp")
    return app
