"""API v1 shapes. They follow contracts/openapi.yaml; fields marked "added" extend it.

Confidence fields are null whenever no model produced a number. They are never filled in.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Verdict = Literal["COMPLIANT", "POTENTIAL_DEVIATION", "REVIEW_REQUIRED", "PROCESSING_FAILED"]
Scenario = Literal["NORMALLY_OPEN_CLOSURE", "PREVIOUS_TRAIN_NOT_PASSED", "TRAIN_MOVEMENT_CANCELLED", "NORMALLY_CLOSED_CONFIRMATION",
                   "RECLOSURE_AFTER_OPENING", "PERMISSION_TO_OPEN", "UNKNOWN"]  # fmt: skip
JobState = Literal["queued", "processing", "completed", "failed"]
RuleStatus = Literal["PASS", "FAIL", "INSUFFICIENT_EVIDENCE", "REVIEW_REQUIRED", "NOT_APPLICABLE"]
Origin = Literal["SYNTHETIC_DEMO", "AUTHORIZED_REAL", "LOCAL_TEST"]
ReviewState = Literal["PENDING", "ACCEPTED", "CORRECTED", "ESCALATED", "NOT_REQUIRED"]
Decision = Literal["ACCEPT_AI", "CORRECT_FIELDS", "MARK_UNCERTAIN", "ESCALATE_SAFETY"]
Language = Literal["auto", "te", "hi", "en", "mixed"]
Level = Literal["HIGH", "MEDIUM", "LOW"]


class ErrorBody(BaseModel):
    code: str
    message: str
    retryable: bool
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class Span(BaseModel):
    start_sec: float
    end_sec: float


class Recording(BaseModel):
    recording_id: str
    filename: str
    content_type: str
    size_bytes: int
    duration_sec: float | None
    sample_rate_hz: int | None = None
    channels: int | None = None
    sha256: str
    duplicate_of: str | None = None
    station_code: str | None = None
    gate_id_hint: str | None = None
    language_hint: str
    recorded_at: str | None = None
    data_origin: Origin
    uploaded_at: str


class Stage(BaseModel):
    stage: Literal["AUDIO_PREPROCESS", "DIARIZATION", "ASR_TRANSCRIPTION", "EVENT_EXTRACTION", "TRANSACTION_CORRELATION", "RULE_VALIDATION", "CONFIDENCE_ROUTING"]
    status: Literal["pending", "running", "completed", "failed", "skipped"]
    progress_pct: int = 0
    message: str | None = None
    latency_ms: int | None = None


class JobError(BaseModel):
    code: str
    message: str
    retryable: bool
    failed_stage: str | None = None


class JobStatus(BaseModel):
    job_id: str
    recording_id: str
    status: JobState
    progress_pct: int
    stages: list[Stage]
    error: JobError | None = None
    created_at: str
    updated_at: str


class JobSummary(BaseModel):
    job_id: str
    recording_id: str
    filename: str
    station_code: str | None = None
    gate_ids: list[str] = Field(default_factory=list)
    train_numbers: list[str] = Field(default_factory=list)
    scenario: Scenario = "UNKNOWN"
    status: JobState
    overall_verdict: Verdict
    overall_confidence: float | None = None
    review_status: ReviewState
    exception_count: int = 0
    uncertain_count: int = 0
    duration_sec: float | None = None
    languages_detected: list[str] = Field(default_factory=list)
    data_origin: Origin
    created_at: str


class JobPage(BaseModel):
    items: list[JobSummary]
    total: int
    limit: int
    offset: int


class ExtractedSpan(BaseModel):
    field: Literal["GATE_ID", "TRAIN_NUMBER", "DIRECTION", "MASTER_PN", "GATE_PN", "ACTION", "DEPARTURE_NOTICE"]
    raw_text: str
    normalized_value: str
    start_char: int
    end_char: int
    confidence: float | None = None
    alternatives: list[str] = Field(default_factory=list)


class TranscriptSegment(BaseModel):
    segment_id: str
    start_sec: float
    end_sec: float
    speaker_label: str
    speaker_role: Literal["STATION_MASTER", "GATE_KEEPER", "UNKNOWN", "OVERLAPPING"]
    role_confidence: float | None = None
    text_original: str
    text_english_gloss: str | None = None
    language: str
    asr_confidence: float | None = None
    asr_confidence_kind: str | None = None  # added: what the number means
    asr_provider: str
    audio_quality_flag: Literal["CLEAN", "NOISY", "OVERLAPPING", "CLIPPED", "TRUNCATED", "LOW_SIGNAL"]
    extracted_spans: list[ExtractedSpan] = Field(default_factory=list)
    action: str | None = None  # added: what the message does, e.g. INSTRUCT_CLOSE
    notes: list[str] = Field(default_factory=list)  # added


class FieldValue(BaseModel):
    field_name: str
    value: str | None
    raw_text: str | None = None
    confidence: float | None = None
    status: Literal["CONFIRMED", "UNCERTAIN", "MISSING", "CONFLICTING"]
    alternatives: list[str] = Field(default_factory=list)
    evidence_segment_ids: list[str] = Field(default_factory=list)
    timestamp_range: Span | None = None


class Window(BaseModel):
    target: float
    min: float
    max: float


class LinkedRecording(BaseModel):
    recording_id: str
    job_id: str
    filename: str
    offset_sec: float | None  # its start, on this recording's clock


class Transaction(BaseModel):
    transaction_id: str
    gate_id: str | None
    train_number: str | None
    direction: Literal["UP", "DN", "UNKNOWN"]
    gate_normal_position: Literal["NORMALLY_OPEN", "NORMALLY_CLOSED", "UNKNOWN"]
    scenario: Scenario
    communication_type: Literal["SINGLE_GATE", "MULTI_TRAIN_SINGLE_CALL", "MULTI_GATE_GROUP", "DEPARTURE_NOTIFICATION", "UNKNOWN"]
    association_status: Literal["CORRELATED", "AMBIGUOUS_COLLISION", "INCOMPLETE", "UNATTRIBUTED"]
    verdict: Verdict
    master_pn: str | None
    gate_pn: str | None
    instruction_time_sec: float | None
    confirmation_time_sec: float | None
    departure_notice_time_sec: float | None = None
    observed_interval_sec: float | None
    interval_uncertainty_sec: float | None = None  # added
    expected_interval_sec: Window | None
    fields: list[FieldValue]
    evidence_segment_ids: list[str]
    linked_recordings: list[LinkedRecording] = Field(default_factory=list)  # added: other calls that belong to it
    notes: list[str] = Field(default_factory=list)  # added


class ReviewQuestion(BaseModel):
    """Added: the one thing to settle, where to listen, and what to send back for each answer."""

    prompt: str
    field: str
    options: list[str]
    recording_id: str
    start_sec: float
    end_sec: float
    answers: dict[str, dict[str, str]]
    accepts_value: bool  # a value may also be typed: send {target_id: event_id, field, value}
    event_id: str | None = None
    passage_id: str  # to type what is said instead: send {target_id: passage_id, field: "text", value}


class RuleEvaluation(BaseModel):
    rule_id: str
    rule_name: str
    category: Literal["IDENTITY", "SEQUENCE", "PN_CORRELATION", "TIMING", "SPEAKER_ROLE", "DEPARTURE_ASSURANCE", "EVIDENCE_QUALITY", "DUPLICATE"]
    status: RuleStatus
    severity: Literal["INFO", "WARNING", "CRITICAL"]
    confidence: float | None = None
    confidence_level: Level
    explanation: str
    observed_value: str | None = None
    expected_value: str | None = None
    transaction_id: str
    evidence_segment_ids: list[str]
    timestamp_range: Span | None = None
    requires_human_review: bool
    configurable_rule_ref: str | None = None
    engine_result: str  # added: the finer result class, e.g. MISSING_INFORMATION
    rule_source: str  # added
    readings_tested: int = 1  # added
    readings_failing: int = 0  # added
    error_source: str | None = None  # added: audio, transcription, speaker, extraction, correlation or protocol
    question: ReviewQuestion | None = None  # added


class TimelineNode(BaseModel):
    node_id: str
    stage: Literal["AUDIO", "TRANSCRIPT", "EVENT", "RULE", "EVIDENCE"]
    label: str
    detail: str
    start_sec: float
    end_sec: float
    status: Literal["NORMAL", "PASS", "WARNING", "DEVIATION", "UNCERTAIN"]
    linked_ids: list[str]


class FieldCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transaction_id: str
    field_name: str
    original_value: str | None = None
    corrected_value: str = Field(max_length=200)
    reason: str | None = Field(None, max_length=500)


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: str
    field: Literal["gate", "train", "direction", "pn", "act", "role", "association", "speech", "interval", "confirm", "text"]
    value: str = Field(max_length=2000)


class ReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Decision
    reviewer_name: str = Field(min_length=2, max_length=80)
    reviewer_role: str | None = Field(None, max_length=120)
    comment: str = Field(min_length=3, max_length=2000)
    field_corrections: list[FieldCorrection] = Field(default_factory=list, max_length=50)
    answers: list[Answer] = Field(default_factory=list, max_length=50)  # added: copied from question.answers


class Review(BaseModel):
    review_id: str
    job_id: str
    decision: Decision
    reviewer_name: str
    reviewer_role: str | None = None
    comment: str
    machine_verdict_snapshot: Verdict
    field_corrections: list[FieldCorrection] = Field(default_factory=list)
    answers: list[Answer] = Field(default_factory=list)
    created_at: str


class ReviewList(BaseModel):
    job_id: str
    entries: list[Review]


class AudioMetrics(BaseModel):
    snr_db: float | None
    noise_level: Literal["LOW", "MODERATE", "HIGH", "SEVERE"]
    overlap_ratio: float | None
    truncated_tail_detected: bool
    duplicate_warning: str | None = None
    problems: list[str] = Field(default_factory=list)  # added


class Provenance(BaseModel):
    asr_provider: str
    asr_model: str
    diarization_model: str
    rule_engine: str
    analyzed_at: str
    fallback_used: bool = False  # added
    fallback_reason: str | None = None  # added


class ReviewedOutcome(BaseModel):
    """Added: the result after human corrections. The machine result above it never changes."""

    overall_verdict: Verdict
    transactions: list[Transaction]
    rule_evaluations: list[RuleEvaluation]
    evaluated_at: str


class Analysis(BaseModel):
    job_id: str
    recording: Recording
    rule_pack_version: str
    audio_metrics: AudioMetrics | None = None
    overall_verdict: Verdict
    overall_confidence: float | None = None
    confidence_level: Level
    model_provenance: Provenance
    transcript_segments: list[TranscriptSegment]
    transactions: list[Transaction]
    rule_evaluations: list[RuleEvaluation]
    evidence_timeline: list[TimelineNode]
    review_status: ReviewState
    review_history: list[Review]
    data_origin: Origin
    disclaimer: str
    reviewed: ReviewedOutcome | None = None


class ReportExport(BaseModel):
    report_id: str
    generated_at: str
    data_origin: Origin
    disclaimer: str
    analysis: Analysis
    audit_head: str | None = None  # added: latest audit hash, to keep with the printed report


class Totals(BaseModel):
    total_recordings: int
    compliant: int
    potential_deviations: int
    review_required: int
    pending_reviews: int
    failed_jobs: int
    timing_deviations: int
    pn_deviations: int
    sequence_deviations: int
    gates_monitored: int


class GateRow(BaseModel):
    gate_id: str
    station_code: str | None = None  # gate numbers repeat from station to station
    total: int
    compliant: int
    potential_deviations: int
    review_required: int


class ScenarioCount(BaseModel):
    scenario: Scenario
    count: int


class VerdictCount(BaseModel):
    verdict: Verdict
    count: int


class Dashboard(BaseModel):
    totals: Totals
    gate_breakdown: list[GateRow]
    scenario_breakdown: list[ScenarioCount]
    verdict_distribution: list[VerdictCount]
    data_origin: Origin
    counted_per: str = "recording; gate rows count transactions"  # added


class RulePackInfo(BaseModel):
    version: str
    label: str
    approval_status: Literal["DRAFT_PENDING_RAILWAY_APPROVAL", "RAILWAY_APPROVED"]
    pn_interval_target_sec: float
    pn_interval_tolerance_sec: float
    departure_notice_mode: Literal["ASSURANCE_ONLY_NO_AUTO_VIOLATION", "MANDATORY_WHEN_APPLICABLE"]
    enabled_scenarios: list[Scenario]
    effective_from: str  # added
    effective_to: str | None = None  # added


class RulePackList(BaseModel):
    active_version: str
    rule_packs: list[RulePackInfo]


class ServiceState(BaseModel):
    name: str
    status: Literal["HEALTHY", "DEGRADED", "UNAVAILABLE", "NOT_CONFIGURED"]
    detail: str
    latency_ms: int | None = None


class ModelState(BaseModel):
    role: str
    provider: str
    model_id: str
    loaded: bool
    license: str | None = None


class RecentError(BaseModel):
    timestamp: str
    component: str
    message: str
    recovery_hint: str


class SignedIn(BaseModel):
    """Added: the holder of the access token. Reviews carry this name."""

    name: str | None
    role: Literal["viewer", "reviewer", "admin"]


class SystemStatus(BaseModel):
    backend_reachable: bool = True
    api_version: str
    mode: Literal["LIVE_API_MODE"] = "LIVE_API_MODE"
    rule_pack_version: str
    services: list[ServiceState]
    models: list[ModelState]
    recent_errors: list[RecentError]
    checked_at: str
    signed_in: SignedIn | None = None  # added; null when no access tokens are set


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    api_version: str
    timestamp: str


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recording_id: str
    rule_pack_version: str | None = None
    language_hint: Language = "auto"
    enable_offline_fallback: bool = True


class CoverageCreate(BaseModel):
    """Added: "every call of this station up to this time has been supplied". Without it, a message
    that is absent from the recordings is never reported as a deviation."""

    model_config = ConfigDict(extra="forbid")
    complete_until: str
    declared_by: str = Field(min_length=2, max_length=80)


class Coverage(BaseModel):
    station_code: str
    complete_until: str
    declared_by: str


class AuditState(BaseModel):
    intact: bool
    entries: int
    first_bad_entry: int | None
    head: str | None
