import { Clock, Info, UserCheck } from 'lucide-react';
import type { RuleEvaluation } from '../types/api';
import { formatTime } from '../utils/format';
import { ConfidencePill, RuleStatusBadge } from './StatusBadge';

interface CompliancePanelProps {
  rules: RuleEvaluation[];
  rulePackVersion: string;
  onSeek: (startSec: number) => void;
}

export function CompliancePanel({ rules, rulePackVersion, onSeek }: CompliancePanelProps) {
  return (
    <section className="rounded-lg border border-border-hairline bg-surface">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-hairline px-5 py-3.5">
        <div>
          <h3 className="text-sm font-semibold text-ink">Rule-by-Rule Compliance Evaluation</h3>
          <p className="text-xs text-ink-muted">
            Deterministic rules evaluated against version{' '}
            <span className="font-mono font-medium text-ink-secondary">{rulePackVersion}</span>{' '}
            (draft thresholds pending Railway approval).
          </p>
        </div>
        <span className="inline-flex items-center gap-1 rounded border border-status-info-border bg-status-info-bg px-2.5 py-1 text-[11px] font-medium text-status-info-text">
          <Info className="h-3.5 w-3.5" aria-hidden="true" />
          Decision-Support Only
        </span>
      </div>

      {rules.length === 0 ? (
        <div className="p-6 text-sm text-ink-secondary">
          No rule evaluations exist for this recording (processing failed prior to rule validation).
        </div>
      ) : (
        <div className="divide-y divide-border-hairline">
          {rules.map((rule) => (
            <div key={`${rule.transaction_id}-${rule.rule_id}`} className="p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-ink">
                      {rule.rule_id}
                    </span>
                    <RuleStatusBadge status={rule.status} />
                    <span className="rounded border border-border-hairline bg-surface-subtle px-1.5 py-0.5 text-[10px] font-medium uppercase text-ink-muted">
                      {rule.category.replace(/_/g, ' ')}
                    </span>
                    {rule.requires_human_review && (
                      <span className="inline-flex items-center gap-1 rounded border border-status-warn-border bg-status-warn-bg px-1.5 py-0.5 text-[10px] font-semibold text-status-warn-text">
                        <UserCheck className="h-3 w-3" aria-hidden="true" />
                        Human Review Flagged
                      </span>
                    )}
                  </div>
                  <h4 className="mt-1.5 text-sm font-semibold text-ink">{rule.rule_name}</h4>
                </div>

                <div className="flex items-center gap-2">
                  <ConfidencePill value={rule.confidence} />
                  {rule.timestamp_range && (
                    <button
                      type="button"
                      onClick={() => onSeek(rule.timestamp_range!.start_sec)}
                      className="inline-flex items-center gap-1 rounded-md border border-border-hairline bg-surface px-2.5 py-1 font-mono text-[11px] font-medium text-teal-700 hover:border-teal-600 hover:bg-teal-50 dark:text-teal-500 tabular-nums"
                    >
                      <Clock className="h-3 w-3" aria-hidden="true" />
                      {formatTime(rule.timestamp_range.start_sec)} –{' '}
                      {formatTime(rule.timestamp_range.end_sec)}
                    </button>
                  )}
                </div>
              </div>

              <p className="mt-2 text-xs leading-relaxed text-ink-secondary">{rule.explanation}</p>

              {(rule.observed_value || rule.expected_value) && (
                <div className="mt-2.5 flex flex-wrap gap-4 text-xs">
                  {rule.observed_value && (
                    <div>
                      <span className="text-ink-muted">Observed: </span>
                      <span className="font-mono font-semibold text-ink">
                        {rule.observed_value}
                      </span>
                    </div>
                  )}
                  {rule.expected_value && (
                    <div>
                      <span className="text-ink-muted">Expected: </span>
                      <span className="font-mono font-medium text-ink-secondary">
                        {rule.expected_value}
                      </span>
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
