export type JobStatus = 'queued' | 'processing' | 'completed' | 'failed';

export type Verdict =
  | 'COMPLIANT'
  | 'POTENTIAL_DEVIATION'
  | 'REVIEW_REQUIRED'
  | 'PROCESSING_FAILED';

export type ScenarioType =
  | 'NORMALLY_OPEN_CLOSURE'
  | 'PREVIOUS_TRAIN_NOT_PASSED'
  | 'TRAIN_MOVEMENT_CANCELLED'
  | 'NORMALLY_CLOSED_CONFIRMATION'
  | 'RECLOSURE_AFTER_OPENING'
  | 'PERMISSION_TO_OPEN'
  | 'UNKNOWN';

export type SpeakerRole = 'STATION_MASTER' | 'GATE_KEEPER' | 'UNKNOWN' | 'OVERLAPPING';

export type RuleStatus =
  | 'PASS'
  | 'FAIL'
  | 'INSUFFICIENT_EVIDENCE'
  | 'REVIEW_REQUIRED'
  | 'NOT_APPLICABLE';

export type ConfidenceLevel = 'HIGH' | 'MEDIUM' | 'LOW';

export type DataOrigin = 'SYNTHETIC_DEMO' | 'AUTHORIZED_REAL' | 'LOCAL_TEST';

export type ReviewStatus = 'PENDING' | 'ACCEPTED' | 'CORRECTED' | 'ESCALATED' | 'NOT_REQUIRED';

export type ReviewDecision =
  | 'ACCEPT_AI'
  | 'CORRECT_FIELDS'
  | 'MARK_UNCERTAIN'
  | 'ESCALATE_SAFETY';

export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    retryable: boolean;
    details?: Record<string, unknown>;
    request_id?: string;
  };
}

export interface Recording {
  recording_id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  duration_sec: number | null;
  sample_rate_hz?: number | null;
  channels?: number | null;
  sha256: string;
  duplicate_of: string | null;
  station_code?: string | null;
  gate_id_hint?: string | null;
  language_hint: string;
  recorded_at?: string | null;
  data_origin: DataOrigin;
  uploaded_at: string;
}

export interface PipelineStageProgress {
  stage:
    | 'AUDIO_PREPROCESS'
    | 'DIARIZATION'
    | 'ASR_TRANSCRIPTION'
    | 'EVENT_EXTRACTION'
    | 'TRANSACTION_CORRELATION'
    | 'RULE_VALIDATION'
    | 'CONFIDENCE_ROUTING';
  status: 'pending' | 'running' | 'completed' | 'failed' | 'skipped';
  progress_pct: number;
  message?: string | null;
  latency_ms?: number | null;
}

export interface AnalysisJobStatus {
  job_id: string;
  recording_id: string;
  status: JobStatus;
  progress_pct: number;
  stages: PipelineStageProgress[];
  error?: {
    code: string;
    message: string;
    retryable: boolean;
    failed_stage?: string;
  } | null;
  created_at: string;
  updated_at: string;
}

export interface AnalysisJobSummary {
  job_id: string;
  recording_id: string;
  filename: string;
  station_code?: string | null;
  gate_ids: string[];
  train_numbers: string[];
  scenario: ScenarioType;
  status: JobStatus;
  overall_verdict: Verdict;
  overall_confidence: number | null;
  review_status: ReviewStatus;
  exception_count: number;
  uncertain_count: number;
  duration_sec: number | null;
  languages_detected: string[];
  data_origin: DataOrigin;
  created_at: string;
}

export interface ExtractedSpan {
  field:
    | 'GATE_ID'
    | 'TRAIN_NUMBER'
    | 'DIRECTION'
    | 'MASTER_PN'
    | 'GATE_PN'
    | 'ACTION'
    | 'DEPARTURE_NOTICE';
  raw_text: string;
  normalized_value: string;
  start_char: number;
  end_char: number;
  confidence: number | null;
  alternatives: string[];
}

export interface TranscriptSegment {
  segment_id: string;
  start_sec: number;
  end_sec: number;
  speaker_label: string;
  speaker_role: SpeakerRole;
  role_confidence: number | null;
  text_original: string;
  text_english_gloss?: string | null;
  language: string;
  asr_confidence: number | null;
  asr_provider: string;
  audio_quality_flag: 'CLEAN' | 'NOISY' | 'OVERLAPPING' | 'CLIPPED' | 'TRUNCATED' | 'LOW_SIGNAL';
  extracted_spans: ExtractedSpan[];
}

export interface ExtractedFieldValue {
  field_name: string;
  value: string | null;
  raw_text?: string | null;
  confidence: number | null;
  status: 'CONFIRMED' | 'UNCERTAIN' | 'MISSING' | 'CONFLICTING';
  alternatives: string[];
  evidence_segment_ids: string[];
  timestamp_range?: { start_sec: number; end_sec: number } | null;
}

export interface GateTrainTransaction {
  transaction_id: string;
  gate_id: string | null;
  train_number: string | null;
  direction: 'UP' | 'DN' | 'UNKNOWN';
  gate_normal_position: 'NORMALLY_OPEN' | 'NORMALLY_CLOSED' | 'UNKNOWN';
  scenario: ScenarioType;
  communication_type:
    | 'SINGLE_GATE'
    | 'MULTI_TRAIN_SINGLE_CALL'
    | 'MULTI_GATE_GROUP'
    | 'DEPARTURE_NOTIFICATION'
    | 'UNKNOWN';
  association_status: 'CORRELATED' | 'AMBIGUOUS_COLLISION' | 'INCOMPLETE' | 'UNATTRIBUTED';
  verdict: Verdict;
  master_pn: string | null;
  gate_pn: string | null;
  instruction_time_sec: number | null;
  confirmation_time_sec: number | null;
  departure_notice_time_sec: number | null;
  observed_interval_sec: number | null;
  expected_interval_sec: { target: number; min: number; max: number } | null;
  fields: ExtractedFieldValue[];
  evidence_segment_ids: string[];
}

export interface RuleEvaluation {
  rule_id: string;
  rule_name: string;
  category:
    | 'IDENTITY'
    | 'SEQUENCE'
    | 'PN_CORRELATION'
    | 'TIMING'
    | 'SPEAKER_ROLE'
    | 'DEPARTURE_ASSURANCE'
    | 'EVIDENCE_QUALITY'
    | 'DUPLICATE';
  status: RuleStatus;
  severity: 'INFO' | 'WARNING' | 'CRITICAL';
  confidence: number | null;
  confidence_level: ConfidenceLevel;
  readings_tested?: number;
  readings_failing?: number;
  explanation: string;
  observed_value?: string | null;
  expected_value?: string | null;
  transaction_id: string;
  evidence_segment_ids: string[];
  timestamp_range?: { start_sec: number; end_sec: number } | null;
  requires_human_review: boolean;
  configurable_rule_ref?: string | null;
  question?: ReviewQuestion | null;
}

/** One answer in the form the backend accepts; copied from ReviewQuestion.answers. */
export interface ReviewAnswer {
  target_id: string;
  field: string;
  value: string;
}

export interface ReviewQuestion {
  prompt: string;
  field: string;
  options: string[];
  recording_id: string;
  start_sec: number;
  end_sec: number;
  answers: Record<string, ReviewAnswer>;
  accepts_value: boolean;
  event_id?: string | null;
  passage_id: string;
}

export interface EvidenceTimelineNode {
  node_id: string;
  stage: 'AUDIO' | 'TRANSCRIPT' | 'EVENT' | 'RULE' | 'EVIDENCE';
  label: string;
  detail: string;
  start_sec: number;
  end_sec: number;
  status: 'NORMAL' | 'PASS' | 'WARNING' | 'DEVIATION' | 'UNCERTAIN';
  linked_ids: string[];
}

export interface FieldCorrection {
  transaction_id: string;
  field_name: string;
  original_value: string | null;
  corrected_value: string;
  reason?: string;
}

export interface ReviewCreateRequest {
  decision: ReviewDecision;
  reviewer_name: string;
  reviewer_role?: string;
  comment: string;
  field_corrections?: FieldCorrection[];
  answers?: ReviewAnswer[];
}

export interface ReviewEntry {
  review_id: string;
  job_id: string;
  decision: ReviewDecision;
  reviewer_name: string;
  reviewer_role?: string | null;
  comment: string;
  machine_verdict_snapshot: Verdict;
  field_corrections?: FieldCorrection[];
  created_at: string;
}

export interface AnalysisResult {
  job_id: string;
  recording: Recording;
  rule_pack_version: string;
  audio_metrics?: {
    snr_db: number | null;
    noise_level: 'LOW' | 'MODERATE' | 'HIGH' | 'SEVERE';
    overlap_ratio: number | null;
    truncated_tail_detected: boolean;
    duplicate_warning: string | null;
  };
  overall_verdict: Verdict;
  overall_confidence: number | null;
  confidence_level: ConfidenceLevel;
  model_provenance: {
    asr_provider: string;
    asr_model: string;
    diarization_model: string;
    rule_engine: string;
    analyzed_at: string;
  };
  transcript_segments: TranscriptSegment[];
  transactions: GateTrainTransaction[];
  rule_evaluations: RuleEvaluation[];
  evidence_timeline: EvidenceTimelineNode[];
  review_status: ReviewStatus;
  review_history: ReviewEntry[];
  data_origin: DataOrigin;
  disclaimer: string;
  /** Outcome after human corrections; the machine result above it never changes. */
  reviewed?: {
    overall_verdict: Verdict;
    transactions: GateTrainTransaction[];
    rule_evaluations: RuleEvaluation[];
    evaluated_at: string;
  } | null;
  scenario_label?: string;
  demo_note?: string;
  failure_detail?: {
    code: string;
    message: string;
    failed_stage: string;
    retryable: boolean;
  };
}

export interface DashboardSummary {
  totals: {
    total_recordings: number;
    compliant: number;
    potential_deviations: number;
    review_required: number;
    pending_reviews: number;
    failed_jobs: number;
    timing_deviations: number;
    pn_deviations: number;
    sequence_deviations: number;
    gates_monitored: number;
  };
  gate_breakdown: Array<{
    station_code?: string | null;
    gate_id: string;
    total: number;
    compliant: number;
    potential_deviations: number;
    review_required: number;
  }>;
  scenario_breakdown: Array<{ scenario: ScenarioType; count: number }>;
  verdict_distribution: Array<{ verdict: Verdict; count: number }>;
  data_origin: DataOrigin;
}

export interface RulePack {
  version: string;
  label: string;
  approval_status: 'DRAFT_PENDING_RAILWAY_APPROVAL' | 'RAILWAY_APPROVED';
  pn_interval_target_sec: number;
  pn_interval_tolerance_sec: number;
  departure_notice_mode: 'ASSURANCE_ONLY_NO_AUTO_VIOLATION' | 'MANDATORY_WHEN_APPLICABLE';
  enabled_scenarios: ScenarioType[];
}

export interface SystemStatus {
  backend_reachable: boolean;
  api_version: string;
  mode: 'LIVE_API_MODE';
  rule_pack_version: string;
  services: Array<{
    name: string;
    status: 'HEALTHY' | 'DEGRADED' | 'UNAVAILABLE' | 'NOT_CONFIGURED';
    detail: string;
    latency_ms: number | null;
  }>;
  models: Array<{
    role: string;
    provider: string;
    model_id: string;
    loaded: boolean;
    license: string | null;
  }>;
  signed_in?: { name: string | null; role: 'viewer' | 'reviewer' | 'admin' } | null;
  recent_errors: Array<{
    timestamp: string;
    component: string;
    message: string;
    recovery_hint: string;
  }>;
  checked_at: string;
}
