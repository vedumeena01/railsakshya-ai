"""Turns stored engine results into the API shapes. No judgement is made here."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from typing import Any

from ai_engine.pipeline import corrected
from ai_engine.rules import SPOKEN_OF, RulePack
from ai_engine.schema import DANGER, NOTHING_NEW, UNHEARD, Act, CheckResult, Event, Finding, Segment, Slot, Transaction

from . import contract as c
from .service import STAGES, Service

DISCLAIMER = ("Decision support for authorised reviewers. Not a safety clearance and not an instruction to move a train or operate a gate. "
              "Judged against a DEMONSTRATION rule pack that no railway authority has approved.")  # fmt: skip
SCENARIOS: dict[str, c.Scenario] = {
    "NORMAL_CLOSURE": "NORMALLY_OPEN_CLOSURE", "PREVIOUS_TRAIN_NOT_PASSED": "PREVIOUS_TRAIN_NOT_PASSED", "MOVEMENT_CANCELLED": "TRAIN_MOVEMENT_CANCELLED",
    "CLOSURE_CONFIRMATION": "NORMALLY_CLOSED_CONFIRMATION", "RECLOSURE_AFTER_OPENING": "RECLOSURE_AFTER_OPENING", "PERMISSION_TO_OPEN": "PERMISSION_TO_OPEN",
}  # fmt: skip
STATUS: dict[CheckResult, c.RuleStatus] = {
    CheckResult.PASS: "PASS", CheckResult.POTENTIAL_EXCEPTION: "FAIL", CheckResult.MISSING_INFORMATION: "FAIL", CheckResult.INSUFFICIENT_EVIDENCE: "INSUFFICIENT_EVIDENCE",
    CheckResult.CONFLICTING_EVIDENCE: "REVIEW_REQUIRED", CheckResult.HUMAN_REVIEW_REQUIRED: "REVIEW_REQUIRED", CheckResult.NOT_APPLICABLE: "NOT_APPLICABLE",
}  # fmt: skip
CATEGORY = {"required": "PN_CORRELATION", "agree": "IDENTITY", "pn_readback": "PN_CORRELATION", "pn_distinct": "PN_CORRELATION", "order": "SEQUENCE",
            "interval": "TIMING", "association": "IDENTITY", "trains_passed": "SEQUENCE"}  # fmt: skip
SPAN = {"gate": "GATE_ID", "train": "TRAIN_NUMBER", "direction": "DIRECTION"}


def status_of(f: Finding, pack: RulePack | None) -> c.RuleStatus:
    """Only a rule whose breach is a deviation may show FAIL. An informational rule notes an absence; a review rule asks."""
    status = STATUS[f.result]
    spec = pack.rules.get(f.rule_id) if pack else None
    if status != "FAIL" or spec is None or spec.severity == "deviation":
        return status
    return "INSUFFICIENT_EVIDENCE" if spec.severity == "info" else "REVIEW_REQUIRED"


def pack_of(service: Service, t: Transaction) -> RulePack | None:
    return next((p for p in service.packs if p.id == t.rulepack and p.version == t.rulepack_version), None)


def iso(t: float | None) -> str | None:
    return None if t is None else datetime.fromtimestamp(t, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def recording(r: dict[str, Any]) -> c.Recording:
    return c.Recording(recording_id=r["id"], filename=r["filename"], content_type=r["content_type"], size_bytes=r["size_bytes"], duration_sec=r["duration_s"], sample_rate_hz=r["sample_rate"],
                       channels=r["channels"], sha256=r["sha256"], station_code=r["station"], gate_id_hint=r["gate_hint"], language_hint=r["language_hint"],
                       recorded_at=iso(r["recorded_at"]), data_origin=r["data_origin"], uploaded_at=iso(r["uploaded_at"]) or "")  # fmt: skip


def job_status(j: dict[str, Any]) -> c.JobStatus:
    stages = json.loads(j["stages"])
    done = sum(100 if s["status"] == "completed" else s["progress_pct"] for s in stages)
    return c.JobStatus(job_id=j["id"], recording_id=j["recording_id"], status=j["status"], progress_pct=100 if j["status"] == "completed" else round(done / len(STAGES)),
                       stages=stages, error=json.loads(j["error"]) if j["error"] else None, created_at=iso(j["created_at"]) or "", updated_at=iso(j["updated_at"]) or "")  # fmt: skip


def review(r: dict[str, Any]) -> c.Review:
    return c.Review(review_id=r["id"], job_id=r["job_id"], decision=r["decision"], reviewer_name=r["reviewer_name"], reviewer_role=r["reviewer_role"], comment=r["comment"],
                    machine_verdict_snapshot=r["machine_verdict"], field_corrections=json.loads(r["field_corrections"]),
                    answers=[c.Answer(target_id=x["target_id"], field=x["field"], value=x["value"]) for x in json.loads(r["corrections"])], created_at=iso(r["created_at"]) or "")  # fmt: skip


def review_state(verdict: str | None, reviews: list[dict[str, Any]]) -> c.ReviewState:
    if reviews:
        last = max(reviews, key=lambda r: r["created_at"])["decision"]
        state: dict[str, c.ReviewState] = {"ACCEPT_AI": "ACCEPTED", "CORRECT_FIELDS": "CORRECTED", "MARK_UNCERTAIN": "PENDING", "ESCALATE_SAFETY": "ESCALATED"}
        return state[last]
    return "NOT_REQUIRED" if verdict == "COMPLIANT" else "PENDING"


def rule_pack(p: RulePack) -> c.RulePackInfo:
    window = next(r for r in p.rules.values() if r.check == "interval")
    lo, hi = float(window.min_s or 0), float(window.max_s or 0)
    return c.RulePackInfo(version=f"{p.id}-{p.version}", label=p.title, approval_status="RAILWAY_APPROVED" if p.approved_by else "DRAFT_PENDING_RAILWAY_APPROVAL",
                          pn_interval_target_sec=(lo + hi) / 2, pn_interval_tolerance_sec=(hi - lo) / 2, departure_notice_mode="ASSURANCE_ONLY_NO_AUTO_VIOLATION",
                          enabled_scenarios=[SCENARIOS[s] for s in p.scenarios], effective_from=str(p.effective_from), effective_to=str(p.effective_to) if p.effective_to else None)  # fmt: skip


class Presenter:
    """Builds the analysis of one job. Times are seconds on the clock of the job's own recording."""

    def __init__(self, service: Service, job: dict[str, Any]) -> None:
        self.s, self.job, store = service, job, service.store
        rec = store.row("SELECT * FROM recordings WHERE id=?", job["recording_id"])
        assert rec is not None
        self.rec = rec
        self.lane = service._lane(rec)
        self.info = next(i for i in self.lane.infos if i.id == rec["id"])
        self.segments = {x.id: x for x in self.lane.segments}
        self.events = {x.id: x for x in self.lane.events}
        self.filenames = {i.id: i.filename for i in self.lane.infos}
        self.starts = {i.id: i.started_at for i in self.lane.infos}
        self.reviews = store.rows("SELECT * FROM reviews WHERE job_id=? ORDER BY created_at", job["id"])
        saved = store.row("SELECT provenance FROM machine_results WHERE job_id=?", job["id"])
        self.provenance = json.loads(saved["provenance"]) if saved else {}

    def shift(self, recording_id: str) -> float | None:
        if recording_id == self.rec["id"]:
            return 0.0
        a, b = self.starts.get(recording_id), self.rec["recorded_at"]
        return None if a is None or b is None else a - b

    def here(self, at: float | None) -> float | None:
        """An engine time (absolute when the recording start is known) as seconds in this recording."""
        return None if at is None else round(at - (self.rec["recorded_at"] or 0.0), 3)

    def span(self, recording_id: str, start: float, end: float) -> c.Span | None:
        d = self.shift(recording_id)
        return None if d is None else c.Span(start_sec=round(start + d, 3), end_sec=round(end + d, 3))

    # --- transcript ---------------------------------------------------------------------------
    def segment(self, s: Segment) -> c.TranscriptSegment:
        spans, events = [], [e for e in self.events.values() if e.segment_id == s.id]
        for e in events:
            for sl in e.slots.values():
                field = {"master": "MASTER_PN", "readback": "MASTER_PN", "gate": "GATE_PN"}.get(e.pn_kind or "") if sl.field == "pn" else SPAN[sl.field]
                at = s.text.find(sl.raw_text) if sl.raw_text else -1
                if field and at >= 0 and sl.best != UNHEARD:
                    spans.append(c.ExtractedSpan(field=field, raw_text=sl.raw_text, normalized_value=sl.best, start_char=at, end_char=at + len(sl.raw_text), alternatives=sl.values[1:]))
        quality = self.info.quality
        flag = "OVERLAPPING" if s.overlap else "LOW_SIGNAL" if not s.intelligible else "NOISY" if quality and quality.grade != "good" else "CLEAN"
        return c.TranscriptSegment(
            segment_id=s.id, start_sec=s.start, end_sec=s.end, speaker_label=s.speaker, speaker_role="OVERLAPPING" if s.overlap else s.role.value, text_original=s.text, language=s.language or "unknown",
            asr_confidence=s.asr_confidence, asr_confidence_kind=s.asr_confidence_kind, asr_provider=s.asr_provider or "none", audio_quality_flag=flag,
            extracted_spans=sorted(spans, key=lambda x: x.start_char), action=" + ".join(dict.fromkeys(e.act.value for e in events if e.act is not Act.OTHER)) or None, notes=s.notes,
        )  # fmt: skip

    # --- transactions ----------------------------------------------------------------------------
    def field(self, name: str, slots: list[tuple[Event, Slot]], value: str | None) -> c.FieldValue:
        heard = [(e, s) for e, s in slots if s.best != UNHEARD]
        if not heard:
            return c.FieldValue(field_name=name, value=None, status="UNCERTAIN" if slots else "MISSING", evidence_segment_ids=[e.segment_id for e, _ in slots])
        e, s = heard[0]
        bests = {x.best for _, x in heard}
        others = sorted({v for _, x in heard for v in x.values if v != UNHEARD} - {value or s.best})
        status = "CONFLICTING" if len(bests) > 1 else "CONFIRMED" if all(x.certain for _, x in heard) and any(x.checked for _, x in heard) else "UNCERTAIN"
        return c.FieldValue(field_name=name, value=value or s.best, raw_text=s.raw_text, status=status, alternatives=others,
                            evidence_segment_ids=list(dict.fromkeys(x.segment_id for x, _ in heard)), timestamp_range=self.span(e.recording_id, s.start, s.end))  # fmt: skip

    def transaction(self, t: Transaction) -> c.Transaction:
        events = [self.events[i] for i in t.event_ids if i in self.events]

        def slots(field: str, kind: str | None = None) -> list[tuple[Event, Slot]]:
            return [(e, e.slots[field]) for e in events if field in e.slots and (kind is None or e.pn_kind == kind)]

        fields = [self.field("gate_id", slots("gate"), t.gate), self.field("train_number", slots("train"), t.train), self.field("direction", slots("direction"), t.direction),
                  self.field("master_pn", slots("pn", "master"), t.master_pn), self.field("gate_pn", slots("pn", "gate"), t.gate_pn)]  # fmt: skip
        pack = pack_of(self.s, t)
        rule = next((pack.rules[f.rule_id] for f in t.findings if f.rule_id in pack.rules and pack.rules[f.rule_id].check == "interval"), None) if pack else None
        elsewhere = list(dict.fromkeys(e.recording_id for e in events if e.recording_id != self.rec["id"]))
        jobs = {r["recording_id"]: r["job_id"] for r in self.lane.jobs}
        gone = next((e for e in events if e.act is Act.DEPARTED), None)
        scenario = SCENARIOS.get(t.scenario, "UNKNOWN")
        return c.Transaction(
            transaction_id=t.id, gate_id=t.gate, train_number=t.train, direction=t.direction if t.direction in ("UP", "DN") else "UNKNOWN",
            gate_normal_position="NORMALLY_CLOSED" if scenario == "NORMALLY_CLOSED_CONFIRMATION" else "NORMALLY_OPEN" if scenario == "NORMALLY_OPEN_CLOSURE" else "UNKNOWN",
            scenario=scenario, communication_type="SINGLE_GATE" if len({e.id for e in events}) and not self.crowded(t) else self.crowded(t) or "UNKNOWN",
            association_status={"ambiguous": "AMBIGUOUS_COLLISION", "incomplete": "INCOMPLETE"}.get(t.association, "CORRELATED"), verdict=t.outcome.value,
            master_pn=t.master_pn, gate_pn=t.gate_pn, instruction_time_sec=self.here(t.instruction_at), confirmation_time_sec=self.here(t.confirmation_at),
            departure_notice_time_sec=(self.span(gone.recording_id, gone.start, gone.end) or c.Span(start_sec=0, end_sec=0)).start_sec if gone else None,
            observed_interval_sec=t.interval_s, interval_uncertainty_sec=t.interval_uncertainty_s,
            expected_interval_sec=c.Window(target=(rule.min_s + rule.max_s) / 2, min=rule.min_s, max=rule.max_s) if rule and rule.min_s is not None and rule.max_s is not None else None,
            fields=fields, evidence_segment_ids=list(dict.fromkeys(e.segment_id for e in events)),
            linked_recordings=[c.LinkedRecording(recording_id=r, job_id=jobs[r], filename=self.filenames[r], offset_sec=self.shift(r)) for r in elsewhere if r in jobs], notes=t.association_notes,
        )  # fmt: skip

    def crowded(self, t: Transaction) -> Any:
        """Several movements in this one recording: more than one gate, or more than one train."""
        around = [x for x in self.shown if x.event_ids and x.event_ids[0].startswith(self.rec["id"])]
        if len({x.gate for x in around if x.gate}) > 1:
            return "MULTI_GATE_GROUP"
        return "MULTI_TRAIN_SINGLE_CALL" if len({x.train for x in around if x.train}) > 1 else None

    def rule(self, t: Transaction, f: Finding) -> c.RuleEvaluation:
        pack = pack_of(self.s, t)
        spec = pack.rules.get(f.rule_id) if pack else None
        status, when = status_of(f, pack), next((self.span(e.recording_id, e.start, e.end) for e in f.evidence), None)
        minor = spec is not None and spec.severity == "info"
        observed = expected = None
        if spec and spec.check == "interval":
            expected = f"{spec.min_s:g}-{spec.max_s:g} s"
            observed = None if t.interval_s is None else f"{t.interval_s:.1f} s" + (f" (+/- {t.interval_uncertainty_s:.1f})" if t.interval_uncertainty_s else "")
        q = f.question
        return c.RuleEvaluation(
            rule_id=f.rule_id, rule_name=f.rule_title, category="DEPARTURE_ASSURANCE" if spec and spec.event == "DEPARTED" else CATEGORY.get(spec.check, "EVIDENCE_QUALITY") if spec else "EVIDENCE_QUALITY",
            status=status, severity="CRITICAL" if status == "FAIL" and not minor else "WARNING" if status in ("FAIL", "INSUFFICIENT_EVIDENCE", "REVIEW_REQUIRED") and not minor else "INFO",
            confidence_level="HIGH" if status in ("PASS", "FAIL", "NOT_APPLICABLE") else "LOW", explanation=f.explanation, observed_value=observed, expected_value=expected,
            transaction_id=t.id, evidence_segment_ids=[e.segment_id for e in f.evidence], timestamp_range=when, requires_human_review=status in ("INSUFFICIENT_EVIDENCE", "REVIEW_REQUIRED") and not minor,
            configurable_rule_ref=f"{t.rulepack}-{t.rulepack_version}#{f.rule_id}", engine_result=f.result.value, rule_source=f.rule_source, readings_tested=f.readings_tested,
            readings_failing=f.readings_failing, error_source=f.error_source,
            question=c.ReviewQuestion(prompt=q.prompt, field=q.field, options=q.options, recording_id=q.recording_id, start_sec=q.start, end_sec=q.end, answers=q.answers,
                                      accepts_value=q.field in ("gate", "train", "direction", "pn"), event_id=q.event_id, passage_id=self.passage(q.recording_id, q.start, q.end, q.event_id)) if q else None,
        )  # fmt: skip

    def passage(self, recording_id: str, start: float, end: float, event_id: str | None) -> str:
        """What a reviewer retypes: the segment asked about, or the whole call if no speech was found in it."""
        if event_id in self.events:
            return self.events[event_id].segment_id
        near = [s for s in self.segments.values() if s.recording_id == recording_id]
        return max(near, key=lambda s: min(end, s.end) - max(start, s.start)).id if near else recording_id

    def unexplained(self, ids: list[str]) -> list[c.RuleEvaluation]:
        """Messages that belong to no transaction. They keep the recording open, so the reviewer must see them."""
        out = []
        for e in (self.events[i] for i in ids if i in self.events):

            def says(field: str, value: str, event: Event = e) -> dict[str, str]:
                return {"target_id": event.id, "field": field, "value": value}

            # Wording the system has never met must not be a dead end: the person says what kind of message it is, and the rules go on from there.
            answers = {NOTHING_NEW: says("confirm", NOTHING_NEW)} | {name: says("act", act.value) for act, name in SPOKEN_OF.items() if act is not e.act} | {DANGER: says("confirm", DANGER)}
            q = c.ReviewQuestion(
                prompt=f'What does this message say? It was recognised as "{e.text[:160]}".', field="act", options=list(answers),
                recording_id=e.recording_id, start_sec=e.start, end_sec=e.end, accepts_value=False, event_id=e.id, passage_id=e.segment_id, answers=answers,
            )  # fmt: skip
            if f"reviewer: {DANGER}" in e.notes:
                out.append(self._note("S02", "Every message is understood and belongs to a transaction", "A reviewer heard a sign of danger in this message. Escalate it; the figures of the call do not settle this.", e))
                continue
            why = f'This message may report {e.warning}: "{" … ".join(e.unexplained)}". It belongs to no transaction, so the recording cannot be called compliant.' if e.warning else "One message could not be tied to any transaction, so the recording cannot be called compliant."
            out.append(self._note("S02", "Every message is understood and belongs to a transaction", why, e, q))
        return out

    def _note(self, rid: str, name: str, why: str, e: Event | None = None, q: c.ReviewQuestion | None = None) -> c.RuleEvaluation:
        return c.RuleEvaluation(rule_id=rid, rule_name=name, category="EVIDENCE_QUALITY", status="REVIEW_REQUIRED", severity="WARNING", confidence_level="LOW", explanation=why, transaction_id="UNLINKED",
                                evidence_segment_ids=[e.segment_id] if e else [], timestamp_range=self.span(e.recording_id, e.start, e.end) if e else None, requires_human_review=True,
                                engine_result=CheckResult.HUMAN_REVIEW_REQUIRED.value, rule_source="built-in safeguard", error_source="extraction", question=q)  # fmt: skip

    def rules(self, found: list[Transaction], loose: list[str]) -> list[c.RuleEvaluation]:
        out = [self.rule(t, f) for t in found for f in t.findings] + self.unexplained(loose)
        if not found:
            out.append(self._note("S03", "At least one transaction is identified", "No gate instruction or confirmation was recognised. A person must listen to the recording."))
        alarms = {e.segment_id for e in self.events.values() if e.warning}
        # What needs attention comes first, and a possible danger before everything else.
        return sorted(out, key=lambda r: 0 if r.rule_id in ("S02", "S04") and alarms & set(r.evidence_segment_ids) else 1 if r.status == "FAIL" else 2 if r.requires_human_review else 3)

    # --- the whole ---------------------------------------------------------------------------------
    def load(self, kind: str) -> tuple[list[Transaction], dict[str, Any]] | None:
        row = self.s.store.latest_evaluation(self.job["id"], kind)
        return None if row is None else ([Transaction.model_validate(t) for t in json.loads(row["transactions"])], row)

    def timeline(self, found: list[Transaction]) -> list[c.TimelineNode]:
        nodes = []
        for e in sorted((e for e in self.events.values() if e.recording_id == self.rec["id"]), key=lambda e: e.start):
            said = ", ".join(f"{k} {s.best}" for k, s in e.slots.items() if s.best != UNHEARD)
            nodes.append(c.TimelineNode(node_id=f"N-{e.id}", stage="EVENT" if e.act is not Act.OTHER else "TRANSCRIPT", label=e.act.value.replace("_", " ").title(), detail=said or e.text[:120],
                                        start_sec=e.start, end_sec=e.end, status="NORMAL" if e.act_certain and e.act is not Act.OTHER else "UNCERTAIN", linked_ids=[e.segment_id]))  # fmt: skip
        for t in found:
            for f in t.findings:
                when = next((self.span(x.recording_id, x.start, x.end) for x in f.evidence), None)
                status = status_of(f, pack_of(self.s, t))
                if when and status not in ("PASS", "NOT_APPLICABLE"):
                    nodes.append(c.TimelineNode(node_id=f"N-{t.id}-{f.rule_id}", stage="RULE", label=f"{f.rule_id} {f.rule_title}", detail=f.explanation, start_sec=when.start_sec, end_sec=when.end_sec,
                                                status="DEVIATION" if status == "FAIL" else "UNCERTAIN", linked_ids=[x.segment_id for x in f.evidence]))  # fmt: skip
        return sorted(nodes, key=lambda n: n.start_sec)

    def analysis(self) -> c.Analysis:
        machine = self.load("machine")
        assert machine is not None
        found, row = machine
        self.shown = found
        q, used = self.info.quality, self.provenance.get("asr") or []
        metrics = None
        if q:
            snr = q.snr_db
            level = "SEVERE" if q.grade == "unusable" else "LOW" if snr is None or snr >= 20 else "MODERATE" if snr >= 12 else "HIGH"
            speech = sum(s.end - s.start for s in self.lane.segments if s.recording_id == self.rec["id"])
            over = sum(s.end - s.start for s in self.lane.segments if s.recording_id == self.rec["id"] and s.overlap)
            last = max((s.end for s in self.lane.segments if s.recording_id == self.rec["id"]), default=0.0)
            metrics = c.AudioMetrics(
                snr_db=snr, noise_level=level, overlap_ratio=round(over / speech, 3) if speech else None, truncated_tail_detected=bool(speech) and q.duration_s - last < 0.3, problems=q.problems
            )
        packs = sorted({f"{t.rulepack}-{t.rulepack_version}" for t in found}) or [rule_pack(self.s.active_pack(self.rec["recorded_at"])).version]
        out = c.Analysis(
            job_id=self.job["id"], recording=recording(self.rec), rule_pack_version=", ".join(packs), audio_metrics=metrics, overall_verdict=row["verdict"],
            confidence_level="LOW" if row["verdict"] == "REVIEW_REQUIRED" else "HIGH",
            model_provenance=c.Provenance(
                asr_provider=", ".join(dict.fromkeys(p for p, _ in used)) or "none", asr_model=", ".join(dict.fromkeys(m for _, m in used if m)) or "none", diarization_model=self.provenance.get("speakers", "unknown"),
                rule_engine=f"ai_engine {self.provenance.get('engine_version', '?')}", analyzed_at=iso(self.provenance.get("analyzed_at")) or "",
                fallback_used=bool(self.provenance.get("fallback_reason")), fallback_reason=self.provenance.get("fallback_reason"),
            ),
            transcript_segments=[self.segment(s) for s in sorted(self.lane.segments, key=lambda s: s.start) if s.recording_id == self.rec["id"]],
            transactions=[self.transaction(t) for t in found], rule_evaluations=self.rules(found, json.loads(row["unlinked"])), evidence_timeline=self.timeline(found),
            review_status=review_state(row["verdict"], self.reviews), review_history=[review(r) for r in self.reviews], data_origin=self.rec["data_origin"], disclaimer=DISCLAIMER,
        )  # fmt: skip
        if after := self.load("reviewed"):
            self.shown, latest = after
            fixes = self.s.corrections([j["job_id"] for j in self.lane.jobs])
            events, segments = corrected(self.lane.events, self.lane.segments, self.lane.infos, fixes, self.s.engine_config(self.rec["station"]))
            self.events, self.segments = {e.id: e for e in events}, {s.id: s for s in segments}
            out.reviewed = c.ReviewedOutcome(overall_verdict=latest["verdict"], transactions=[self.transaction(t) for t in self.shown],
                                             rule_evaluations=self.rules(self.shown, json.loads(latest["unlinked"])), evaluated_at=iso(latest["created_at"]) or "")  # fmt: skip
        return out


def summary(service: Service, j: dict[str, Any]) -> c.JobSummary:
    """One row of the job list. `j` is a job joined with its recording (see api.JOBS_SQL)."""
    row = service.store.latest_evaluation(j["id"], "machine")
    found = [Transaction.model_validate(t) for t in json.loads(row["transactions"])] if row else []
    states = [status_of(f, pack_of(service, t)) for t in found for f in t.findings]
    saved = service.store.row("SELECT segments FROM machine_results WHERE job_id=?", j["id"])
    languages = sorted({s["language"] for s in json.loads(saved["segments"]) if s["language"]}) if saved else []
    verdict = "PROCESSING_FAILED" if j["status"] == "failed" else row["verdict"] if row else "REVIEW_REQUIRED"
    return c.JobSummary(
        job_id=j["id"], recording_id=j["recording_id"], filename=j["filename"], station_code=j["station"], gate_ids=sorted({t.gate for t in found if t.gate}), train_numbers=sorted({t.train for t in found if t.train}),
        scenario=SCENARIOS.get(found[0].scenario, "UNKNOWN") if found else "UNKNOWN", status=j["status"], overall_verdict=verdict,
        review_status=review_state(verdict, service.store.rows("SELECT * FROM reviews WHERE job_id=?", j["id"])), exception_count=states.count("FAIL"),
        uncertain_count=states.count("REVIEW_REQUIRED") + states.count("INSUFFICIENT_EVIDENCE") + (len(json.loads(row["unlinked"])) if row else 0), duration_sec=j["duration_s"], languages_detected=languages,
        data_origin=j["data_origin"], created_at=iso(j["created_at"]) or "",
    )  # fmt: skip


def dashboard(service: Service, rows: list[dict[str, Any]], gate: str | None) -> c.Dashboard:
    items = [summary(service, j) for j in rows]
    if gate:
        items = [i for i in items if gate in i.gate_ids]
    kinds: dict[str, set[str]] = {"TIMING": set(), "PN_CORRELATION": set(), "SEQUENCE": set()}
    gates: dict[tuple[str, str], dict[str, int]] = {}  # (station, gate): the same number at two stations is two gates
    scenarios: dict[c.Scenario, int] = {}
    checks = {p.id + p.version + rid: CATEGORY.get(r.check, "") for p in service.packs for rid, r in p.rules.items()}
    for i in items:
        row = service.store.latest_evaluation(i.job_id, "machine")
        for t in (Transaction.model_validate(x) for x in json.loads(row["transactions"])) if row else ():
            scenarios[SCENARIOS.get(t.scenario, "UNKNOWN")] = scenarios.get(SCENARIOS.get(t.scenario, "UNKNOWN"), 0) + 1
            for f in t.findings:
                kind = checks.get(t.rulepack + t.rulepack_version + f.rule_id, "")
                if status_of(f, pack_of(service, t)) == "FAIL" and kind in kinds:
                    kinds[kind].add(i.job_id)
            if t.gate and (not gate or t.gate == gate):
                row_of = gates.setdefault((i.station_code or "", t.gate), {})
                row_of[t.outcome.value] = row_of.get(t.outcome.value, 0) + 1
    verdicts = [i.overall_verdict for i in items if i.status in ("completed", "failed")]
    origins = {i.data_origin for i in items}
    return c.Dashboard(
        totals=c.Totals(total_recordings=len({i.recording_id for i in items if i.status in ("completed", "failed")}), compliant=verdicts.count("COMPLIANT"), potential_deviations=verdicts.count("POTENTIAL_DEVIATION"),
                        review_required=verdicts.count("REVIEW_REQUIRED"), pending_reviews=sum(i.review_status == "PENDING" and i.status == "completed" for i in items), failed_jobs=verdicts.count("PROCESSING_FAILED"),
                        timing_deviations=len(kinds["TIMING"]), pn_deviations=len(kinds["PN_CORRELATION"]), sequence_deviations=len(kinds["SEQUENCE"]), gates_monitored=len(gates)),
        gate_breakdown=[c.GateRow(gate_id=g, station_code=s or None, total=sum(v.values()), compliant=v.get("COMPLIANT", 0), potential_deviations=v.get("POTENTIAL_DEVIATION", 0), review_required=v.get("REVIEW_REQUIRED", 0)) for (s, g), v in sorted(gates.items())],
        scenario_breakdown=[c.ScenarioCount(scenario=s, count=n) for s, n in sorted(scenarios.items())], verdict_distribution=[c.VerdictCount(verdict=v, count=verdicts.count(v)) for v in dict.fromkeys(verdicts)],
        data_origin="AUTHORIZED_REAL" if "AUTHORIZED_REAL" in origins else "LOCAL_TEST" if "LOCAL_TEST" in origins else "SYNTHETIC_DEMO",
    )  # fmt: skip


def now() -> str:
    return iso(time.time()) or ""
