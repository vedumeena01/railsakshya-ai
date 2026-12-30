import { Clock, GitMerge } from 'lucide-react';
import type { GateTrainTransaction } from '../types/api';
import { formatTime, scenarioLabel } from '../utils/format';
import { ConfidencePill, VerdictBadge } from './StatusBadge';

interface StructuredInfoPanelProps {
  transactions: GateTrainTransaction[];
  onSeek: (startSec: number) => void;
}

const FIELD_STATUS_CLS = {
  CONFIRMED: 'border-status-pass-border bg-status-pass-bg text-status-pass-text',
  UNCERTAIN: 'border-status-warn-border bg-status-warn-bg text-status-warn-text',
  MISSING: 'border-border-hairline bg-surface-subtle text-ink-muted',
  CONFLICTING: 'border-status-fail-border bg-status-fail-bg text-status-fail-text',
};

export function StructuredInfoPanel({ transactions, onSeek }: StructuredInfoPanelProps) {
  if (transactions.length === 0) {
    return (
      <div className="rounded-lg border border-border-hairline bg-surface p-6 text-sm text-ink-secondary">
        No structured Gate–Train–Direction transactions were extracted for this record.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {transactions.map((tx) => {
        const expected = tx.expected_interval_sec;
        const obs = tx.observed_interval_sec;
        const inRange =
          expected && obs !== null ? obs >= expected.min && obs <= expected.max : null;

        return (
          <section
            key={tx.transaction_id}
            className="rounded-lg border border-border-hairline bg-surface p-5"
          >
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border-hairline pb-3.5">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1 font-mono text-xs font-semibold text-ink">
                    <GitMerge className="h-3.5 w-3.5 text-teal-600" aria-hidden="true" />
                    {tx.transaction_id}
                  </span>
                  <VerdictBadge verdict={tx.verdict} compact />
                  <span className="rounded border border-border-hairline bg-surface-subtle px-2 py-0.5 font-mono text-[10px] font-medium text-ink-secondary">
                    {tx.association_status.replace(/_/g, ' ')}
                  </span>
                </div>
                <p className="mt-1 text-xs font-medium text-ink-secondary">
                  {scenarioLabel(tx.scenario)} · {tx.gate_normal_position.replace(/_/g, ' ')} ·{' '}
                  {tx.communication_type.replace(/_/g, ' ')}
                </p>
              </div>
              {tx.instruction_time_sec !== null && (
                <button
                  type="button"
                  onClick={() => onSeek(tx.instruction_time_sec!)}
                  className="inline-flex items-center gap-1 rounded-md border border-border-hairline px-2.5 py-1 font-mono text-[11px] font-medium text-teal-700 hover:border-teal-600 hover:bg-teal-50 dark:text-teal-500"
                >
                  <Clock className="h-3 w-3" aria-hidden="true" />
                  Jump to {formatTime(tx.instruction_time_sec)}
                </button>
              )}
            </div>

            {/* Key Operational Slots */}
            <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              <div className="rounded-md border border-border-hairline bg-surface-subtle/60 p-2.5">
                <dt className="text-[11px] text-ink-muted">LC Gate</dt>
                <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                  {tx.gate_id ?? 'Missing'}
                </dd>
              </div>
              <div className="rounded-md border border-border-hairline bg-surface-subtle/60 p-2.5">
                <dt className="text-[11px] text-ink-muted">Train Number</dt>
                <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                  {tx.train_number ?? 'Uncertain'}
                </dd>
              </div>
              <div className="rounded-md border border-border-hairline bg-surface-subtle/60 p-2.5">
                <dt className="text-[11px] text-ink-muted">Direction</dt>
                <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">{tx.direction}</dd>
              </div>
              <div className="rounded-md border border-border-hairline bg-surface-subtle/60 p-2.5">
                <dt className="text-[11px] text-ink-muted">Master PN</dt>
                <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                  {tx.master_pn ?? '—'}
                </dd>
              </div>
              <div className="rounded-md border border-border-hairline bg-surface-subtle/60 p-2.5">
                <dt className="text-[11px] text-ink-muted">Gate PN</dt>
                <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                  {tx.gate_pn ?? '—'}
                </dd>
              </div>
              <div className="rounded-md border border-border-hairline bg-surface-subtle/60 p-2.5">
                <dt className="text-[11px] text-ink-muted">Departure Notice</dt>
                <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                  {tx.departure_notice_time_sec !== null
                    ? formatTime(tx.departure_notice_time_sec)
                    : 'Not observed'}
                </dd>
              </div>
            </dl>

            {/* Timing Window Bar */}
            {expected && (
              <div className="mt-4 rounded-md border border-border-hairline p-3">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="font-medium text-ink">
                    Master PN → Gate PN Elapsed Interval (Configurable Draft Rule)
                  </span>
                  <span className="font-mono font-semibold tabular-nums text-ink">
                    Observed: {obs !== null ? `${obs.toFixed(1)}s` : 'N/A'} · Target:{' '}
                    {expected.min}–{expected.max}s ({expected.target}s ±10s)
                  </span>
                </div>
                <div className="relative mt-2 h-3 w-full rounded-full bg-surface-subtle">
                  {/* Acceptable band mapped across 0..180s */}
                  <div
                    className="absolute top-0 h-3 rounded-full bg-status-pass-bg border border-status-pass-border"
                    style={{
                      left: `${(expected.min / 180) * 100}%`,
                      width: `${((expected.max - expected.min) / 180) * 100}%`,
                    }}
                    title="Draft approved timing window (110–130s)"
                  />
                  {obs !== null && (
                    <div
                      className={`absolute -top-0.5 h-4 w-2 rounded-sm ${
                        inRange ? 'bg-status-pass-text' : 'bg-status-fail-text'
                      }`}
                      style={{ left: `${Math.min(98, Math.max(0, (obs / 180) * 100))}%` }}
                      title={`Observed: ${obs.toFixed(1)}s`}
                    />
                  )}
                </div>
                <div className="mt-1 flex justify-between font-mono text-[10px] text-ink-muted">
                  <span>0s</span>
                  <span>90s</span>
                  <span>110–130s target</span>
                  <span>180s+</span>
                </div>
              </div>
            )}

            {/* Field-Level Evidence Table */}
            <div className="mt-4 overflow-x-auto">
              <table className="w-full min-w-[600px] border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-border-hairline text-[11px] uppercase tracking-wide text-ink-muted">
                    <th className="py-2 pr-3">Field</th>
                    <th className="py-2 pr-3">Extracted Value</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Confidence</th>
                    <th className="py-2 pr-3">Alternatives</th>
                    <th className="py-2 text-right">Audio Link</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-hairline">
                  {tx.fields.map((f) => (
                    <tr key={f.field_name}>
                      <td className="py-2 pr-3 font-mono text-ink-secondary">{f.field_name}</td>
                      <td className="py-2 pr-3 font-mono font-semibold text-ink">
                        {f.value ?? f.raw_text ?? 'Missing'}
                      </td>
                      <td className="py-2 pr-3">
                        <span
                          className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${FIELD_STATUS_CLS[f.status]}`}
                        >
                          {f.status}
                        </span>
                      </td>
                      <td className="py-2 pr-3">
                        <ConfidencePill value={f.confidence} />
                      </td>
                      <td className="py-2 pr-3 font-mono text-[11px] text-ink-muted">
                        {f.alternatives.length > 0 ? f.alternatives.join(', ') : '—'}
                      </td>
                      <td className="py-2 text-right">
                        {f.timestamp_range ? (
                          <button
                            type="button"
                            onClick={() => onSeek(f.timestamp_range!.start_sec)}
                            className="font-mono text-[11px] font-medium text-teal-700 hover:underline dark:text-teal-500 tabular-nums"
                          >
                            {formatTime(f.timestamp_range.start_sec)}
                          </button>
                        ) : (
                          <span className="text-ink-muted">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        );
      })}
    </div>
  );
}
