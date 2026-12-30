import {
  AlertTriangle,
  CheckCircle2,
  HelpCircle,
  XCircle,
} from 'lucide-react';
import type { RuleStatus, Verdict } from '../types/api';
import { ruleStatusLabel, verdictLabel } from '../utils/format';

export function VerdictBadge({ verdict, compact = false }: { verdict: Verdict; compact?: boolean }) {
  const styles: Record<Verdict, string> = {
    COMPLIANT:
      'bg-status-pass-bg text-status-pass-text border-status-pass-border',
    POTENTIAL_DEVIATION:
      'bg-status-fail-bg text-status-fail-text border-status-fail-border',
    REVIEW_REQUIRED:
      'bg-status-warn-bg text-status-warn-text border-status-warn-border',
    PROCESSING_FAILED:
      'bg-surface-subtle text-ink-secondary border-border-hairline',
  };

  const Icon =
    verdict === 'COMPLIANT'
      ? CheckCircle2
      : verdict === 'POTENTIAL_DEVIATION'
        ? AlertTriangle
        : verdict === 'REVIEW_REQUIRED'
          ? HelpCircle
          : XCircle;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border font-medium whitespace-nowrap ${styles[verdict]} ${
        compact ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-1 text-xs'
      }`}
    >
      <Icon className={compact ? 'h-3 w-3' : 'h-3.5 w-3.5'} aria-hidden="true" />
      {verdictLabel(verdict)}
    </span>
  );
}

export function RuleStatusBadge({ status }: { status: RuleStatus }) {
  const styles: Record<RuleStatus, string> = {
    PASS: 'bg-status-pass-bg text-status-pass-text border-status-pass-border',
    FAIL: 'bg-status-fail-bg text-status-fail-text border-status-fail-border',
    INSUFFICIENT_EVIDENCE:
      'bg-status-warn-bg text-status-warn-text border-status-warn-border',
    REVIEW_REQUIRED:
      'bg-status-warn-bg text-status-warn-text border-status-warn-border',
    NOT_APPLICABLE:
      'bg-status-info-bg text-status-info-text border-status-info-border',
  };

  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap ${styles[status]}`}
    >
      {ruleStatusLabel(status)}
    </span>
  );
}

export function ConfidencePill({ value }: { value: number | null | undefined }) {
  if (value === null || value === undefined) {
    return (
      <span className="inline-flex items-center rounded bg-surface-subtle px-1.5 py-0.5 font-mono text-[11px] text-ink-muted">
        N/A
      </span>
    );
  }
  const pct = Math.round(value * 100);
  const cls =
    pct >= 80
      ? 'bg-status-pass-bg text-status-pass-text border-status-pass-border'
      : pct >= 60
        ? 'bg-status-warn-bg text-status-warn-text border-status-warn-border'
        : 'bg-status-fail-bg text-status-fail-text border-status-fail-border';

  return (
    <span
      className={`inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[11px] font-medium tabular-nums ${cls}`}
      title={`Estimated confidence: ${pct}%`}
    >
      {pct}%
    </span>
  );
}
