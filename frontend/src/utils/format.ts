import type { ScenarioType, Verdict, RuleStatus, SpeakerRole } from '../types/api';

export function formatTime(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return '—';
  const clamped = Math.max(0, seconds);
  const mins = Math.floor(clamped / 60);
  const secs = Math.floor(clamped % 60);
  const tenths = Math.floor((clamped % 1) * 10);
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}.${tenths}`;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatConfidence(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'not given';
  return `${Math.round(value * 100)}%`;
}

/** The evidence level comes from the engine: HIGH when every plausible reading agrees, LOW when a person must decide. */
export function evidenceLabel(value: number | null | undefined, level: string): string {
  return value === null || value === undefined ? level.charAt(0) + level.slice(1).toLowerCase() : formatConfidence(value);
}

export function verdictLabel(verdict: Verdict): string {
  switch (verdict) {
    case 'COMPLIANT':
      return 'Compliant';
    case 'POTENTIAL_DEVIATION':
      return 'Potential Deviation';
    case 'REVIEW_REQUIRED':
      return 'Review Required';
    case 'PROCESSING_FAILED':
      return 'Processing Failed';
  }
}

export function ruleStatusLabel(status: RuleStatus): string {
  switch (status) {
    case 'PASS':
      return 'Pass';
    case 'FAIL':
      return 'Potential Exception';
    case 'INSUFFICIENT_EVIDENCE':
      return 'Insufficient Evidence';
    case 'REVIEW_REQUIRED':
      return 'Human Review Required';
    case 'NOT_APPLICABLE':
      return 'Not Applicable';
  }
}

export function scenarioLabel(scenario: ScenarioType): string {
  switch (scenario) {
    case 'NORMALLY_OPEN_CLOSURE':
      return 'Normal Closure (Normally-Open Gate)';
    case 'PREVIOUS_TRAIN_NOT_PASSED':
      return 'Previous Train Not Passed';
    case 'TRAIN_MOVEMENT_CANCELLED':
      return 'Train Movement Cancelled';
    case 'NORMALLY_CLOSED_CONFIRMATION':
      return 'Closure Confirmation (Normally-Closed)';
    case 'RECLOSURE_AFTER_OPENING':
      return 'Re-closure After Permitted Opening';
    case 'PERMISSION_TO_OPEN':
      return 'Permission to Open Gate';
    case 'UNKNOWN':
      return 'Unclassified / Ambiguous';
  }
}

export function speakerRoleLabel(role: SpeakerRole): string {
  switch (role) {
    case 'STATION_MASTER':
      return 'Station Master (SM)';
    case 'GATE_KEEPER':
      return 'Gate Keeper (GK)';
    case 'OVERLAPPING':
      return 'Overlapping Speech';
    case 'UNKNOWN':
      return 'Unidentified Speaker';
  }
}

export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function computeSha256Hex(buffer: ArrayBuffer): Promise<string> {
  if (!crypto?.subtle) {
    return Promise.resolve(`local-len-${buffer.byteLength}`);
  }
  return crypto.subtle.digest('SHA-256', buffer).then((digest) =>
    Array.from(new Uint8Array(digest))
      .map((b) => b.toString(16).padStart(2, '0'))
      .join(''),
  );
}
