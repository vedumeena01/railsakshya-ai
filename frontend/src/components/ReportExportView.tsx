import { Download, FileSpreadsheet, Printer } from 'lucide-react';
import type { AnalysisResult } from '../types/api';
import { buildReportJson, buildRulesCsv, triggerDownload } from '../utils/export';
import { evidenceLabel, formatDateTime, formatTime, ruleStatusLabel, scenarioLabel, verdictLabel } from '../utils/format';
import { VerdictBadge } from './StatusBadge';

interface ReportExportViewProps {
  analysis: AnalysisResult;
}

export function ReportExportView({ analysis }: ReportExportViewProps) {
  const handleJsonExport = () => {
    const json = buildReportJson(analysis);
    triggerDownload(json, `${analysis.job_id}_evidence_report.json`, 'application/json');
  };

  const handleCsvExport = () => {
    const csv = buildRulesCsv(analysis);
    triggerDownload(csv, `${analysis.job_id}_rule_checks.csv`, 'text/csv;charset=utf-8');
  };

  const handlePrint = () => {
    window.print();
  };

  return (
    <div className="space-y-4">
      <div className="no-print flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border-hairline bg-surface p-4">
        <div>
          <h3 className="text-sm font-semibold text-ink">Export Evidence-Backed Report</h3>
          <p className="text-xs text-ink-muted">
            Generate printable audit sheets, structured JSON bundles, or rule-level CSV exports.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleJsonExport}
            className="inline-flex items-center gap-1.5 rounded-md border border-border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink transition hover:border-teal-600 hover:bg-teal-50"
          >
            <Download className="h-3.5 w-3.5 text-teal-600" aria-hidden="true" />
            Export JSON
          </button>
          <button
            type="button"
            onClick={handleCsvExport}
            className="inline-flex items-center gap-1.5 rounded-md border border-border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink transition hover:border-teal-600 hover:bg-teal-50"
          >
            <FileSpreadsheet className="h-3.5 w-3.5 text-teal-600" aria-hidden="true" />
            Export CSV
          </button>
          <button
            type="button"
            onClick={handlePrint}
            className="inline-flex items-center gap-1.5 rounded-md bg-navy-900 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-navy-800"
          >
            <Printer className="h-3.5 w-3.5" aria-hidden="true" />
            Print / Save PDF
          </button>
        </div>
      </div>

      {/* Printable Report Sheet */}
      <article className="print-card rounded-lg border border-border-hairline bg-surface p-6 space-y-5">
        {analysis.data_origin === 'SYNTHETIC_DEMO' && (
          <div className="rounded-md border border-status-info-border bg-status-info-bg px-4 py-2 text-xs font-semibold text-status-info-text">
            SYNTHETIC DEMONSTRATION REPORT — Fictional fixture data. Not real Indian Railways
            audio, not verified model accuracy, and not an official compliance certificate.
          </div>
        )}

        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-border-hairline pb-4">
          <div>
            <div className="font-mono text-xs font-semibold uppercase tracking-wider text-teal-700 dark:text-teal-500">
              RailSakshya AI · Compliance Review Record
            </div>
            <h2 className="mt-1 text-lg font-semibold text-ink">{analysis.recording.filename}</h2>
            <p className="mt-0.5 text-xs text-ink-secondary">
              Job <span className="font-mono">{analysis.job_id}</span> · Rule pack{' '}
              <span className="font-mono">{analysis.rule_pack_version}</span> · Generated{' '}
              {formatDateTime(new Date().toISOString())}
            </p>
          </div>
          <div className="text-right">
            <VerdictBadge verdict={analysis.overall_verdict} />
            <div className="mt-1 text-xs text-ink-secondary">
              Review: <strong>{analysis.review_status.replace(/_/g, ' ')}</strong> · Evidence:{' '}
              <span className="font-mono">{evidenceLabel(analysis.overall_confidence, analysis.confidence_level)}</span>
            </div>
            {analysis.reviewed && analysis.review_history.length > 0 && (
              <div className="mt-1 text-xs text-ink-secondary">
                After the reviewer&apos;s answers: <strong>{verdictLabel(analysis.reviewed.overall_verdict)}</strong>. Above is the machine&apos;s own result.
              </div>
            )}
          </div>
        </div>

        <section>
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-muted">
            Reconstructed Gate–Train–Direction Transactions
          </h3>
          {analysis.transactions.length === 0 ? (
            <p className="text-xs text-ink-secondary">None extracted.</p>
          ) : (
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-border-hairline bg-surface-subtle text-[11px] text-ink-secondary">
                  <th className="px-3 py-2">TX ID</th>
                  <th className="px-3 py-2">Gate / Train / Dir</th>
                  <th className="px-3 py-2">Scenario</th>
                  <th className="px-3 py-2">Master / Gate PN</th>
                  <th className="px-3 py-2">Interval</th>
                  <th className="px-3 py-2">Association</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-hairline">
                {analysis.transactions.map((tx) => (
                  <tr key={tx.transaction_id}>
                    <td className="px-3 py-2 font-mono font-medium">{tx.transaction_id}</td>
                    <td className="px-3 py-2 font-mono">
                      {tx.gate_id ?? '—'} / {tx.train_number ?? '—'} / {tx.direction}
                    </td>
                    <td className="px-3 py-2">{scenarioLabel(tx.scenario)}</td>
                    <td className="px-3 py-2 font-mono">
                      {tx.master_pn ?? '—'} / {tx.gate_pn ?? '—'}
                    </td>
                    <td className="px-3 py-2 font-mono tabular-nums">
                      {tx.observed_interval_sec !== null ? `${tx.observed_interval_sec.toFixed(1)}s` : '—'}
                    </td>
                    <td className="px-3 py-2">{tx.association_status.replace(/_/g, ' ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        <section>
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-muted">
            Rule Checks & Evidence Timestamps
          </h3>
          {analysis.rule_evaluations.length === 0 ? (
            <p className="text-xs text-ink-secondary">
              {analysis.failure_detail?.message ?? 'No rule evaluations produced.'}
            </p>
          ) : (
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-border-hairline bg-surface-subtle text-[11px] text-ink-secondary">
                  <th className="px-3 py-2">Rule ID</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Evidence Span</th>
                  <th className="px-3 py-2">Explanation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-hairline">
                {analysis.rule_evaluations.map((rule) => (
                  <tr key={`${rule.transaction_id}-${rule.rule_id}`}>
                    <td className="px-3 py-2 font-mono font-medium whitespace-nowrap">
                      {rule.rule_id}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">{ruleStatusLabel(rule.status)}</td>
                    <td className="px-3 py-2 font-mono whitespace-nowrap tabular-nums">
                      {rule.timestamp_range
                        ? `${formatTime(rule.timestamp_range.start_sec)} – ${formatTime(rule.timestamp_range.end_sec)}`
                        : '—'}
                    </td>
                    <td className="px-3 py-2 text-ink-secondary">{rule.explanation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        <section className="grid grid-cols-1 gap-3 border-t border-border-hairline pt-4 text-xs sm:grid-cols-2">
          <div>
            <h4 className="font-semibold text-ink">Model Provenance</h4>
            <p className="mt-1 font-mono text-[11px] text-ink-secondary">
              ASR: {analysis.model_provenance.asr_provider} ({analysis.model_provenance.asr_model})
              <br />
              Diarization: {analysis.model_provenance.diarization_model}
              <br />
              Rule Engine: {analysis.model_provenance.rule_engine}
            </p>
          </div>
          <div>
            <h4 className="font-semibold text-ink">Human Review Log</h4>
            <p className="mt-1 text-[11px] text-ink-secondary">
              {analysis.review_history.length === 0
                ? 'No human review entries appended yet.'
                : `${analysis.review_history.length} review entry/entries appended (latest: ${analysis.review_history[analysis.review_history.length - 1]?.reviewer_name}).`}
            </p>
          </div>
        </section>
      </article>
    </div>
  );
}
