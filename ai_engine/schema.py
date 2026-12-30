"""Data model shared by the engine, the API and the reports."""
from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field

HUMAN_TRANSCRIPT = "human-transcript"  # asr_provider value for text typed or verified by a person


class Role(StrEnum):
    SM = "STATION_MASTER"
    GK = "GATE_KEEPER"
    UNKNOWN = "UNKNOWN"


class Act(StrEnum):
    INSTRUCT_CLOSE = "INSTRUCT_CLOSE"  # SM: train coming, close the gate
    ASK_CLOSED = "ASK_CLOSED"  # SM: confirm the gate is closed (normally-closed gate)
    READBACK = "READBACK"  # GK repeats the particulars
    GATE_CLOSED = "GATE_CLOSED"  # GK: gate is closed and secured
    PREV_NOT_PASSED = "PREV_NOT_PASSED"  # GK: an earlier train is still to pass
    CANCELLED = "CANCELLED"  # SM: movement cancelled
    REQUEST_OPEN = "REQUEST_OPEN"  # GK asks to open
    PERMIT_OPEN = "PERMIT_OPEN"  # SM allows opening
    TRAIN_PASSED = "TRAIN_PASSED"  # GK: train has passed complete
    DEPARTED = "DEPARTED"  # SM: train has left or passed the station
    OTHER = "OTHER"


ACT_ROLE: dict[Act, Role] = {
    Act.INSTRUCT_CLOSE: Role.SM, Act.ASK_CLOSED: Role.SM, Act.CANCELLED: Role.SM, Act.PERMIT_OPEN: Role.SM,
    Act.DEPARTED: Role.SM, Act.READBACK: Role.GK, Act.GATE_CLOSED: Role.GK, Act.PREV_NOT_PASSED: Role.GK,
    Act.REQUEST_OPEN: Role.GK, Act.TRAIN_PASSED: Role.GK,
}  # fmt: skip


# Answers that settle a whole message. Any other answer settles only the point it was asked about.
HEARD_AS_SHOWN, NOTHING_NEW, UNRELATED = "heard as shown", "nothing new", "unrelated"
# Answers about words the system could not place. Only these settle a warning; no answer about a number does.
NO_DANGER, DANGER = "no danger", "danger"

UNHEARD = "?"  # a number was announced but could not be made out


class Reading(BaseModel):
    """One plausible value. Weight is a share of evidence, not a calibrated probability."""

    value: str
    weight: float
    origin: str  # asr | lexical | acoustic | second_asr | human


class Slot(BaseModel):
    field: str  # gate | train | direction | pn
    readings: list[Reading]
    raw_text: str
    start: float
    end: float
    time_precision: str = "word"  # "estimated" when the recogniser gave no word times
    tolerance_s: float = 0.3  # how far the true time may lie from start or end
    method: str  # cue | length | correction | recovered | unheard | inherited | human
    well_formed: bool = True  # matches the expected number of digits
    checked: bool = False  # confirmed by something other than one transcript (audio score, second recogniser, person)

    @property
    def best(self) -> str:
        return self.readings[0].value

    @property
    def values(self) -> list[str]:
        return [r.value for r in self.readings]

    @property
    def certain(self) -> bool:
        return len(self.readings) == 1 and self.well_formed


class Segment(BaseModel):
    id: str
    recording_id: str
    start: float  # seconds from the start of the original recording
    end: float
    speaker: str = "S?"
    speaker_margin: float | None = None
    overlap: bool = False
    role: Role = Role.UNKNOWN
    text: str = ""
    normalized: str = ""
    language: str = ""
    asr_provider: str = ""
    asr_model: str = ""
    asr_confidence: float | None = None
    asr_confidence_kind: str | None = None
    second_text: str | None = None  # transcript from the second recogniser, if any
    intelligible: bool = True
    notes: list[str] = Field(default_factory=list)


class Event(BaseModel):
    id: str
    recording_id: str
    segment_id: str
    act: Act
    act_method: str  # phrase | classifier | human
    act_certain: bool = True
    reviewed: bool = False  # a person has listened to this message
    role: Role = Role.UNKNOWN
    role_basis: str = "none"  # speaker | wording | both | conflict | none
    slots: dict[str, Slot] = Field(default_factory=dict)
    pn_kind: str | None = None  # master | gate | readback | unknown
    start: float  # seconds within the recording
    end: float
    at: float | None = None  # absolute time (epoch seconds) when the recording start is known
    text: str = ""
    notes: list[str] = Field(default_factory=list)
    unexplained: list[str] = Field(default_factory=list)  # words that no protocol phrase, number or everyday word accounts for
    warning: str | None = None  # the kind of danger those words may report


class CheckResult(StrEnum):
    PASS = "PASS"  # noqa: S105
    POTENTIAL_EXCEPTION = "POTENTIAL_EXCEPTION"
    MISSING_INFORMATION = "MISSING_INFORMATION"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class Outcome(StrEnum):
    """The three outcome classes named in the official problem statement."""

    COMPLIANT = "COMPLIANT"
    POTENTIAL_DEVIATION = "POTENTIAL_DEVIATION"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class Evidence(BaseModel):
    recording_id: str
    segment_id: str
    start: float
    end: float
    text: str
    speaker_role: Role = Role.UNKNOWN


class Question(BaseModel):
    """The single thing a reviewer must settle, and where to listen."""

    field: str
    event_id: str | None
    prompt: str
    options: list[str]
    recording_id: str
    start: float
    end: float
    answers: dict[str, dict[str, str]] = Field(default_factory=dict)  # option -> {target_id, field, value} to submit


class Finding(BaseModel):
    rule_id: str
    rule_title: str
    rule_source: str
    result: CheckResult
    explanation: str
    evidence: list[Evidence] = Field(default_factory=list)
    readings_tested: int = 1
    readings_failing: int = 0
    pivot_fields: list[str] = Field(default_factory=list)
    question: Question | None = None
    error_source: str | None = None  # audio | transcription | speaker | extraction | correlation | protocol


class Transaction(BaseModel):
    id: str
    gate: str | None
    train: str | None
    direction: str | None
    scenario: str
    scenario_title: str = ""
    event_ids: list[str]
    association: str = "clear"  # clear | ambiguous | incomplete
    association_notes: list[str] = Field(default_factory=list)
    master_pn: str | None = None
    gate_pn: str | None = None
    instruction_at: float | None = None
    confirmation_at: float | None = None
    interval_s: float | None = None
    interval_uncertainty_s: float | None = None
    outcome: Outcome = Outcome.REVIEW_REQUIRED
    findings: list[Finding] = Field(default_factory=list)
    rulepack: str = ""
    rulepack_version: str = ""


class AudioQuality(BaseModel):
    duration_s: float
    sample_rate: int
    channels: int
    peak_dbfs: float
    rms_dbfs: float
    clipping_ratio: float
    snr_db: float | None = None
    bandwidth_hz: float | None = None
    speech_s: float = 0.0
    grade: str = "good"  # good | poor | unusable
    problems: list[str] = Field(default_factory=list)


class RecordingInfo(BaseModel):
    id: str
    sha256: str
    filename: str
    started_at: float | None = None  # epoch seconds, from the voice logger
    clock_uncertainty_s: float = 1.0
    station: str | None = None
    line_gate: str | None = None  # gate wired to this logger channel, when there is exactly one
    synthetic: bool = False
    quality: AudioQuality | None = None


class Analysis(BaseModel):
    recordings: list[RecordingInfo]
    segments: list[Segment]
    events: list[Event]
    transactions: list[Transaction]
    unlinked_event_ids: list[str] = Field(default_factory=list)  # heard, but tied to no transaction
    provenance: dict[str, object] = Field(default_factory=dict)
