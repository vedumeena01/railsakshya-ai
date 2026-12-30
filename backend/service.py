"""Runs the engine for the API: job processing, timeline evaluation and review handling."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ai_engine import __version__
from ai_engine.asr.base import ASRProvider, ASRUnavailable
from ai_engine.asr.baselines import english_asr
from ai_engine.asr.bhashini import BhashiniASR
from ai_engine.asr.indic_conformer import IndicConformerASR, models_dir
from ai_engine.audio import AudioError
from ai_engine.extract import Formats
from ai_engine.pipeline import Correction, EngineConfig, Heard, analyse_segments, evaluate_events, overall
from ai_engine.recordings import ASRConfig, transcribe_recording
from ai_engine.rules import RulePack, load_packs, pack_for
from ai_engine.schema import Act, Event, RecordingInfo, Segment, Transaction

from .config import Settings
from .store import Store, new_id

log = logging.getLogger("railsakshya")
STAGES = ("AUDIO_PREPROCESS", "DIARIZATION", "ASR_TRANSCRIPTION", "EVENT_EXTRACTION", "TRANSACTION_CORRELATION", "RULE_VALIDATION", "CONFIDENCE_ROUTING")
STAGE_OF = {"reading audio": 0, "finding speakers": 1, "transcribing": 2}
NEARBY_S = 6 * 3600.0  # recordings this close in time are judged on one timeline
Transcriber = Callable[..., tuple[RecordingInfo, list[Segment], dict[str, Heard]]]


def blank_stages() -> list[dict[str, Any]]:
    return [{"stage": s, "status": "pending", "progress_pct": 0} for s in STAGES]


@dataclass
class Lane:
    """Everything known about one timeline: one station over a stretch of time."""

    jobs: list[dict[str, Any]]
    infos: list[RecordingInfo]
    segments: list[Segment]
    events: list[Event]


class Service:
    def __init__(self, settings: Settings, store: Store | None = None, transcriber: Transcriber = transcribe_recording) -> None:
        self.settings = settings
        self.store = store or Store(settings.database)
        self.packs: list[RulePack] = load_packs(settings.rulepack_dir)
        pack_for(self.packs, None)  # fail at start-up, not in the middle of a job
        self.stations = self._stations(settings.stations_file)
        self._transcribe = transcriber
        self._asr: IndicConformerASR | None = None
        self._english: ASRProvider | None = None
        self._bhashini: BhashiniASR | None = None
        self._wake, self._stop = threading.Event(), threading.Event()
        self._thread: threading.Thread | None = None
        self.judging = threading.RLock()  # evaluations read, then write: one at a time. Always taken BEFORE a store transaction, or two threads can wait for each other
        self._parsed: OrderedDict[str, tuple[RecordingInfo, list[Segment], list[Event]]] = OrderedDict()  # machine results never change
        self._parsing = threading.Lock()

    @staticmethod
    def _stations(path: Path) -> dict[str, dict[str, Any]]:
        if not path.exists():
            return {}
        raw = (yaml.safe_load(path.read_text("utf-8")) or {}).get("stations") or {}
        return {str(k): {"gates": frozenset(str(g) for g in v.get("gates") or ()), "line_gate": v.get("line_gate"), "pn_digits": tuple(v.get("pn_digits") or (2,)), "language": v.get("language")} for k, v in raw.items()}

    # --- recognisers ------------------------------------------------------------------------
    @property
    def local_asr(self) -> IndicConformerASR:
        self._asr = self._asr or IndicConformerASR(self.settings.asr_threads)
        return self._asr

    @property
    def english_asr(self) -> ASRProvider:
        self._english = self._english or english_asr(self.settings.asr_threads)
        return self._english

    @property
    def bhashini(self) -> BhashiniASR:
        self._bhashini = self._bhashini or BhashiniASR()
        return self._bhashini

    @staticmethod
    def voices_available() -> tuple[bool, str]:
        lost = [n for n in ("silero-vad", "speaker-segmentation", "speaker-embedding") if not (models_dir() / n / "model.onnx").exists()]
        return (False, f"missing: {', '.join(lost)}; run scripts/fetch_models.py") if lost else (True, "voice activity, speaker segmentation and speaker embedding models present")

    def _asr_config(self, allow_fallback: bool) -> tuple[ASRConfig, str | None]:
        """The configured recogniser, or the local one with the reason it stood in. Never silent."""
        local = self.local_asr
        offline = ASRConfig(primary=local, aligner=local, fallback={"en": self.english_asr})
        if self.settings.asr == "local":
            return offline, None
        ok, why = self.bhashini.available()
        if ok:  # the local model times BHASHINI's words and cross-checks its numbers
            return ASRConfig(primary=self.bhashini, second=local, aligner=local), None
        if allow_fallback:
            return offline, f"BHASHINI was not used: {why}"
        raise ASRUnavailable(why)

    def engine_config(self, station: str | None) -> EngineConfig:
        cfg = EngineConfig()
        if known := self.stations.get(station or ""):
            cfg.extract.formats = Formats(known_gates=known["gates"], pn=known["pn_digits"])
        return cfg

    # --- worker -----------------------------------------------------------------------------
    def start(self) -> None:
        again, lost = self.store.recover(self.settings.max_attempts)
        if again or lost:
            log.warning("restart: %d interrupted job(s) queued again, %d given up", again, lost)
        self._thread = threading.Thread(target=self._run, name="analysis", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=5)

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def active_pack(self, when: float | None) -> RulePack:
        return pack_for(self.packs, when)

    def wake(self) -> None:
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            job = self.store.claim_job()
            if job is None:
                self._wake.wait(timeout=2)
                self._wake.clear()
                continue
            self.process(job)

    def process(self, job: dict[str, Any]) -> None:
        stages, at = blank_stages(), 0
        begun = time.perf_counter()

        def enter(i: int, share: float = 0.0) -> None:
            nonlocal at, begun
            now = time.perf_counter()
            if i != at:
                stages[at] |= {"status": "completed", "progress_pct": 100, "latency_ms": round((now - begun) * 1000)}
                at, begun = i, now
            stages[i] |= {"status": "running", "progress_pct": round(100 * share)}
            self.store.set_job(job["id"], stages=stages)

        def progress(stage: str, share: float) -> None:
            i = STAGE_OF.get(stage, 0)
            enter(i, max(0.0, (share - 0.2) / 0.7) if i == 2 else 0.0)

        rec = self.store.row("SELECT * FROM recordings WHERE id=?", job["recording_id"])
        assert rec is not None
        try:
            enter(0)
            asr, why = self._asr_config(bool(job["allow_fallback"]))
            station = rec["station"]
            info = RecordingInfo(id=rec["id"], sha256=rec["sha256"], filename=rec["filename"], started_at=rec["recorded_at"], station=station,
                                 line_gate=self.stations.get(station or "", {}).get("line_gate"), synthetic=rec["data_origin"] == "SYNTHETIC_DEMO")  # fmt: skip
            language = {"mixed": "auto"}.get(job["language"], job["language"])
            if language == "auto":  # one short call is thin evidence for a language; the station's usual one is safer
                language = self.stations.get(station or "", {}).get("language") or "auto"
            info, segments, heard = self._transcribe(self.path_of(rec), info, asr, language, progress)
            enter(3)
            analysis = analyse_segments(segments, [info], self.packs, self.engine_config(station), heard)
            used = sorted({(s.asr_provider, s.asr_model) for s in segments})
            provenance = {
                "engine_version": __version__, "asr": used, "fallback_reason": why, "analyzed_at": time.time(),
                "speakers": next((n for s in segments for n in s.notes if n.startswith("speakers separated")), "no speech found"),
            }  # fmt: skip
            enter(4)
            with self.judging, self.store.write():
                self.store.add_machine_result(job["id"], info.model_dump_json(), json.dumps([s.model_dump(mode="json") for s in analysis.segments], ensure_ascii=False),
                                              json.dumps([e.model_dump(mode="json") for e in analysis.events], ensure_ascii=False), provenance)  # fmt: skip
                enter(5)
                self.store.set_job(job["id"], status="completed")
                self.evaluate_around(rec["id"], f"recording {rec['id']} analysed")
                enter(6)
                stages[6] |= {"status": "completed", "progress_pct": 100, "latency_ms": 0}
                self.store.set_job(job["id"], stages=stages)
        except AudioError as e:
            self._fail(job["id"], stages, at, "AUDIO_UNREADABLE", str(e), False)
        except ASRUnavailable as e:
            self._fail(job["id"], stages, at, "MODEL_UNAVAILABLE", str(e), True)
        except Exception as e:
            log.error("job %s failed in %s: %s", job["id"], STAGES[at], type(e).__name__, exc_info=log.isEnabledFor(logging.DEBUG))
            self._fail(job["id"], stages, at, "INTERNAL_ERROR", f"Unexpected {type(e).__name__} during {STAGES[at]}. No result was produced.", True)

    def _fail(self, job: str, stages: list[dict[str, Any]], at: int, code: str, message: str, retryable: bool) -> None:
        stages[at] |= {"status": "failed", "message": message}
        error = {"code": code, "message": message, "retryable": retryable, "failed_stage": STAGES[at]}
        with self.store.write():
            self.store.set_job(job, status="failed", stages=stages, error=error)
            self.store.audit("system", "job.failed", job, code=code, stage=STAGES[at])

    def path_of(self, rec: dict[str, Any]) -> Path:
        return self.settings.recordings_dir / f"{rec['id']}{rec['suffix']}"

    # --- evaluation ---------------------------------------------------------------------------
    def _lane(self, rec: dict[str, Any]) -> Lane:
        """Finished recordings of the same station near this one. Without a station or a clock, only itself."""
        cols = "SELECT j.id AS job_id, r.id AS recording_id, r.recorded_at FROM jobs j JOIN recordings r ON r.id=j.recording_id JOIN machine_results m ON m.job_id=j.id"
        if rec["station"] and rec["recorded_at"] is not None:
            # Only recordings of the same origin: demonstration data never mixes with real data.
            t = rec["recorded_at"]
            rows = self.store.rows(f"{cols} WHERE r.station=? AND r.data_origin=? AND r.recorded_at BETWEEN ? AND ? ORDER BY r.recorded_at", rec["station"], rec["data_origin"], t - NEARBY_S, t + NEARBY_S)
        else:
            rows = self.store.rows(f"{cols} WHERE r.id=?", rec["id"])
        found = [self._machine_result(r["job_id"]) for r in rows]
        return Lane(rows, [i for i, _, _ in found], [s for _, segments, _ in found for s in segments], [e for *_, events in found for e in events])

    def _machine_result(self, job: str) -> tuple[RecordingInfo, list[Segment], list[Event]]:
        """Callers must not change what they get: the engine works on copies when there are corrections."""
        with self._parsing:
            if job in self._parsed:
                self._parsed.move_to_end(job)
                return self._parsed[job]
        r = self.store.row("SELECT info, segments, events FROM machine_results WHERE job_id=?", job)  # not while holding _parsing
        assert r is not None
        result = (RecordingInfo.model_validate_json(r["info"]), [Segment.model_validate(s) for s in json.loads(r["segments"])], [Event.model_validate(e) for e in json.loads(r["events"])])
        with self._parsing:
            self._parsed[job] = result
            while len(self._parsed) > 2000:
                self._parsed.popitem(last=False)
        return result

    def corrections(self, jobs: list[str]) -> list[Correction]:
        marks = ",".join("?" * len(jobs))
        return [Correction.model_validate(c) for r in self.store.rows(f"SELECT corrections FROM reviews WHERE job_id IN ({marks}) ORDER BY created_at", *jobs) for c in json.loads(r["corrections"])]

    def _covered_until(self, rec: dict[str, Any], lane: Lane) -> float | None:
        """How far silence can be trusted. Within a file: to its end. Between files: only if declared."""
        ends = [i.started_at + (i.quality.duration_s if i.quality else 0) for i in lane.infos if i.id == rec["id"] and i.started_at is not None]
        if rec["recorded_at"] is None:
            info = next((i for i in lane.infos if i.id == rec["id"]), None)
            return info.quality.duration_s if info and info.quality else None
        said = self.store.row("SELECT complete_until FROM coverage WHERE station=? ORDER BY id DESC LIMIT 1", rec["station"] or "")
        return max([*ends, *([said["complete_until"]] if said else [])], default=None)

    def judge(self, rec: dict[str, Any], lane: Lane, corrections: list[Correction]) -> tuple[list[Transaction], list[str]]:
        found, loose = evaluate_events(lane.events, lane.segments, lane.infos, self.packs, self.engine_config(rec["station"]), self._covered_until(rec, lane), corrections, about=rec["id"])
        here = {e.id for e in lane.events if e.recording_id == rec["id"]}
        prefix = f"{rec['id']}.s"  # events retyped by a reviewer have new ids but the same recording prefix
        mine = [t for t in found if any(i in here or i.startswith(prefix) for i in t.event_ids)]
        return mine, [i for i in loose if i in here or i.startswith(prefix)]

    def evaluate_around(self, recording_id: str, cause: str) -> None:
        """Judge this recording and its neighbours again, because each call can change the others."""
        with self.judging:
            rec = self.store.row("SELECT * FROM recordings WHERE id=?", recording_id)
            assert rec is not None
            self.evaluate([r["recording_id"] for r in self._lane(rec).jobs], cause)

    def evaluate(self, recording_ids: list[str], cause: str) -> None:
        with self.judging:
            for recording_id in recording_ids:
                rec = self.store.row("SELECT r.*, j.id AS job_id FROM recordings r JOIN jobs j ON j.recording_id=r.id WHERE r.id=?", recording_id)
                assert rec is not None
                lane = self._lane(rec)
                fixes = self.corrections([j["job_id"] for j in lane.jobs])
                for kind, use in (("machine", []), ("reviewed", fixes)):
                    if kind == "reviewed" and not fixes:
                        continue
                    found, loose = self.judge(rec, lane, use)
                    self.store.add_evaluation(rec["job_id"], kind, overall(found, loose).value, json.dumps([t.model_dump(mode="json") for t in found], ensure_ascii=False), loose, cause)

    # --- reviews --------------------------------------------------------------------------------
    def review(self, job: dict[str, Any], body: dict[str, Any]) -> str:
        rec = self.store.row("SELECT * FROM recordings WHERE id=?", job["recording_id"])
        assert rec is not None
        lane = self._lane(rec)
        latest = self.store.latest_evaluation(job["id"], "machine")
        assert latest is not None
        shown = self.store.latest_evaluation(job["id"], "reviewed") or latest
        transactions = [Transaction.model_validate(t) for t in json.loads(shown["transactions"])]
        events = {e.id: e for e in lane.events}
        fixes = [Correction(target_id=a["target_id"], field=a["field"], value=a["value"], reviewer=body["reviewer_name"], note=body["comment"]) for a in body["answers"]]
        fixes += [self._as_correction(c, transactions, events, body) for c in body["field_corrections"]]
        for f in fixes:
            check_value(f)
        rid = new_id("REV")
        with self.judging, self.store.write():
            # Try the corrections before storing anything: an unusable one is refused, not half applied.
            try:
                self.judge(rec, lane, self.corrections([j["job_id"] for j in lane.jobs]) + fixes)
            except (KeyError, ValueError) as e:
                raise ValueError(f"a correction refers to something that does not exist: {e}") from None
            self.store.add_review({"id": rid, "job_id": job["id"], "decision": body["decision"], "reviewer_name": body["reviewer_name"], "reviewer_role": body["reviewer_role"],
                                   "comment": body["comment"], "machine_verdict": latest["verdict"], "field_corrections": body["field_corrections"],
                                   "corrections": [f.model_dump() for f in fixes], "created_at": time.time()})  # fmt: skip
            if fixes:
                self.evaluate_around(rec["id"], f"review {rid}")
        return rid

    @staticmethod
    def _as_correction(c: dict[str, Any], transactions: list[Transaction], events: dict[str, Event], body: dict[str, Any]) -> Correction:
        """The frontend corrects a field of a transaction; the engine corrects the message that said it."""
        t = next((t for t in transactions if t.id == c["transaction_id"]), None)
        if t is None:
            raise ValueError(f"unknown transaction {c['transaction_id']}")
        mine = [events[i] for i in t.event_ids if i in events]
        field = {"gate_id": "gate", "train_number": "train", "master_pn": "pn", "gate_pn": "pn"}.get(c["field_name"], c["field_name"])
        if field not in ("gate", "train", "direction", "pn"):
            raise ValueError(f"unknown field {c['field_name']}")
        if c["field_name"] in ("master_pn", "gate_pn"):
            kind = c["field_name"].split("_")[0]
            acts = {"master": (Act.INSTRUCT_CLOSE, Act.ASK_CLOSED, Act.PERMIT_OPEN), "gate": (Act.GATE_CLOSED,)}[kind]
            target = next((e for e in mine if e.pn_kind == kind and "pn" in e.slots), None) or next((e for e in mine if e.act in acts), None)
        else:
            target = next((e for e in mine if field in e.slots), None) or (mine[0] if mine else None)
        if target is None:
            raise ValueError(f"no message in this transaction could hold {c['field_name']}")
        return Correction(target_id=target.id, field=field, value=c["corrected_value"], reviewer=body["reviewer_name"], note=c.get("reason") or "")


PATTERNS = {"gate": r"[0-9]{1,4}[A-Z]?", "train": r"[0-9]{4,6}", "pn": r"[0-9]{1,4}", "direction": r"UP|DN", "act": "|".join(a.value for a in Act),
            "role": "STATION_MASTER|GATE_KEEPER|UNKNOWN", "speech": "yes|no", "interval": "inside|outside"}  # fmt: skip


def check_value(c: Correction) -> None:
    if c.field == "gate":
        c.value = re.sub(r"^\s*LC[\s-]*", "", c.value, flags=re.I)
    c.value = c.value.strip()
    if c.field in PATTERNS and not re.fullmatch(PATTERNS[c.field], c.value):
        raise ValueError(f"'{c.value[:40]}' is not a valid {c.field}")
    if not c.value:
        raise ValueError(f"the value for {c.field} is empty")
