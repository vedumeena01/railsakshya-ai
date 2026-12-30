import { useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ArrowRight, Search } from 'lucide-react';
import type { AnalysisJobSummary, DashboardSummary, Verdict } from '../types/api';
import {
  evidenceLabel,
  formatDateTime,
  formatTime,
  scenarioLabel,
  verdictLabel,
} from '../utils/format';
import { VerdictBadge } from './StatusBadge';

interface OverviewViewProps {
  summary: DashboardSummary;
  jobs: AnalysisJobSummary[];
  onOpenJob: (jobId: string) => void;
  onGoToUpload: () => void;
}

const VERDICT_COLORS: Record<Verdict, string> = {
  COMPLIANT: '#0f6a4a',
  POTENTIAL_DEVIATION: '#a61b29',
  REVIEW_REQUIRED: '#c06c00',
  PROCESSING_FAILED: '#64748b',
};

export function OverviewView({
  summary,
  jobs,
  onOpenJob,
  onGoToUpload,
}: OverviewViewProps) {
  const [search, setSearch] = useState('');
  const [verdictFilter, setVerdictFilter] = useState<Verdict | 'ALL'>('ALL');

  const filteredJobs = useMemo(() => {
    const q = search.trim().toLowerCase();
    return jobs.filter((job) => {
      if (verdictFilter !== 'ALL' && job.overall_verdict !== verdictFilter) return false;
      if (!q) return true;
      return (
        job.job_id.toLowerCase().includes(q) ||
        job.filename.toLowerCase().includes(q) ||
        job.gate_ids.some((g) => g.toLowerCase().includes(q)) ||
        job.train_numbers.some((t) => t.toLowerCase().includes(q))
      );
    });
  }, [jobs, search, verdictFilter]);

  const kpis = [
    {
      label: 'Recordings Analysed',
      value: summary.totals.total_recordings,
      hint: `${summary.totals.gates_monitored} gates referenced`,
      tone: 'text-ink',
    },
    {
      label: 'Pending Human Reviews',
      value: summary.totals.pending_reviews,
      hint: 'Awaiting inspector disposition',
      tone: 'text-status-warn-text',
    },
    {
      label: 'Detected Exceptions',
      value: summary.totals.potential_deviations,
      hint: `Timing: ${summary.totals.timing_deviations} · PN: ${summary.totals.pn_deviations} · Seq: ${summary.totals.sequence_deviations}`,
      tone: 'text-status-fail-text',
    },
    {
      label: 'Uncertain / Review Routed',
      value: summary.totals.review_required,
      hint: `${summary.totals.failed_jobs} failed job(s) excluded from verdict counts`,
      tone: 'text-teal-600',
    },
  ];

  // The same gate number exists at many stations.
  const gates = summary.gate_breakdown.map((g) => ({ ...g, label: g.station_code ? `${g.station_code} ${g.gate_id}` : g.gate_id }));
  const verdictData = summary.verdict_distribution.map((v) => ({
    ...v,
    label: verdictLabel(v.verdict),
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-ink">Compliance Overview</h1>
          <p className="mt-1 text-sm text-ink-secondary">
            All totals and charts below are computed directly from the currently loaded analysis records.
          </p>
        </div>
        <button
          type="button"
          onClick={onGoToUpload}
          className="inline-flex items-center gap-2 rounded-md bg-navy-900 px-4 py-2 text-sm font-medium text-white transition hover:bg-navy-800"
        >
          Analyse Audio Recording
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      {/* KPI Row */}
      <section aria-label="Summary metrics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((kpi) => (
          <div
            key={kpi.label}
            className="rounded-lg border border-border-hairline bg-surface p-4"
          >
            <div className="text-xs font-medium text-ink-muted">{kpi.label}</div>
            <div className={`mt-2 font-mono text-3xl font-bold tabular-nums ${kpi.tone}`}>
              {kpi.value}
            </div>
            <div className="mt-1.5 text-xs text-ink-secondary">{kpi.hint}</div>
          </div>
        ))}
      </section>

      {/* Charts */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-5">
        <div className="rounded-lg border border-border-hairline bg-surface p-5 lg:col-span-3">
          <h2 className="text-sm font-semibold text-ink">Gate-Wise Compliance Breakdown</h2>
          <p className="mb-4 text-xs text-ink-muted">
            Stacked outcomes across monitored non-interlocked LC gates (active records only).
          </p>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={gates} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--rs-border)" />
                <XAxis dataKey="label" tick={{ fontSize: 12, fill: 'var(--rs-ink-muted)' }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: 'var(--rs-ink-muted)' }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: 'var(--rs-surface)',
                    borderColor: 'var(--rs-border)',
                    color: 'var(--rs-ink)',
                    fontSize: '12px',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '8px' }} />
                <Bar dataKey="compliant" name="Compliant" stackId="a" fill="#0f6a4a" />
                <Bar dataKey="potential_deviations" name="Potential Deviation" stackId="a" fill="#a61b29" />
                <Bar dataKey="review_required" name="Review Required" stackId="a" fill="#c06c00" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-lg border border-border-hairline bg-surface p-5 lg:col-span-2">
          <h2 className="text-sm font-semibold text-ink">Outcome Distribution</h2>
          <p className="mb-4 text-xs text-ink-muted">
            Unclear audio goes to Review Required, never to an automatic deviation.
          </p>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={verdictData} layout="vertical" margin={{ top: 8, right: 16, left: 16, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--rs-border)" />
                <XAxis type="number" allowDecimals={false} tick={{ fontSize: 12, fill: 'var(--rs-ink-muted)' }} />
                <YAxis type="category" dataKey="label" width={120} tick={{ fontSize: 11, fill: 'var(--rs-ink-secondary)' }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: 'var(--rs-surface)',
                    borderColor: 'var(--rs-border)',
                    color: 'var(--rs-ink)',
                    fontSize: '12px',
                  }}
                />
                <Bar dataKey="count" name="Recordings" radius={[0, 4, 4, 0]}>
                  {verdictData.map((entry) => (
                    <Cell key={entry.verdict} fill={VERDICT_COLORS[entry.verdict]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      {/* Jobs Table */}
      <section className="rounded-lg border border-border-hairline bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-hairline p-4">
          <div>
            <h2 className="text-sm font-semibold text-ink">Recent Analysis Jobs</h2>
            <p className="text-xs text-ink-muted">
              Select a recording to inspect waveform, transcript, rule checks, timeline, and human review.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="relative">
              <span className="sr-only">Search jobs</span>
              <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-ink-muted" aria-hidden="true" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search gate, train, ID..."
                className="w-52 rounded-md border border-border-hairline bg-surface py-1.5 pl-8 pr-3 text-xs text-ink placeholder:text-ink-muted"
              />
            </label>
            <label className="sr-only" htmlFor="verdict-filter">
              Filter by verdict
            </label>
            <select
              id="verdict-filter"
              value={verdictFilter}
              onChange={(e) => setVerdictFilter(e.target.value as Verdict | 'ALL')}
              className="rounded-md border border-border-hairline bg-surface px-2.5 py-1.5 text-xs text-ink"
            >
              <option value="ALL">All Verdicts</option>
              <option value="COMPLIANT">Compliant</option>
              <option value="POTENTIAL_DEVIATION">Potential Deviation</option>
              <option value="REVIEW_REQUIRED">Review Required</option>
              <option value="PROCESSING_FAILED">Processing Failed</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-border-hairline bg-surface-subtle text-[11px] font-semibold uppercase tracking-wide text-ink-secondary">
                <th className="px-4 py-2.5">Job / File</th>
                <th className="px-3 py-2.5">Gate · Train</th>
                <th className="px-3 py-2.5">Scenario</th>
                <th className="px-3 py-2.5">Verdict</th>
                <th className="px-3 py-2.5">Evidence</th>
                <th className="px-3 py-2.5">Review</th>
                <th className="px-3 py-2.5">Duration</th>
                <th className="px-4 py-2.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-hairline">
              {filteredJobs.map((job) => (
                <tr key={job.job_id} className="transition hover:bg-surface-subtle/60">
                  <td className="px-4 py-3">
                    <div className="font-mono text-xs font-semibold text-ink">{job.job_id}</div>
                    <div className="max-w-[210px] truncate text-[11px] text-ink-muted" title={job.filename}>
                      {job.filename}
                    </div>
                  </td>
                  <td className="px-3 py-3 font-mono text-ink-secondary">
                    <div>{job.gate_ids.length ? job.gate_ids.join(', ') : '—'}</div>
                    <div className="text-[11px] text-ink-muted">
                      {job.train_numbers.length ? job.train_numbers.join(', ') : '—'}
                    </div>
                  </td>
                  <td className="px-3 py-3 text-ink-secondary">
                    <div className="max-w-[190px]">{scenarioLabel(job.scenario)}</div>
                    <div className="text-[10px] text-ink-muted">{formatDateTime(job.created_at)}</div>
                  </td>
                  <td className="px-3 py-3">
                    <VerdictBadge verdict={job.overall_verdict} compact />
                  </td>
                  <td className="px-3 py-3 font-mono tabular-nums text-ink-secondary">
                    {job.overall_verdict === 'PROCESSING_FAILED' ? '—' : evidenceLabel(job.overall_confidence, job.overall_verdict === 'REVIEW_REQUIRED' ? 'LOW' : 'HIGH')}
                  </td>
                  <td className="px-3 py-3 text-[11px] font-medium text-ink-secondary">
                    {job.review_status.replace(/_/g, ' ')}
                  </td>
                  <td className="px-3 py-3 font-mono tabular-nums text-ink-secondary">
                    {formatTime(job.duration_sec)}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <button
                      type="button"
                      onClick={() => onOpenJob(job.job_id)}
                      className="rounded-md border border-border-hairline bg-surface px-2.5 py-1 text-xs font-medium text-teal-700 transition hover:border-teal-600 hover:bg-teal-50 dark:text-[#5ed0ce] dark:hover:bg-teal-700/20"
                    >
                      Inspect
                    </button>
                  </td>
                </tr>
              ))}
              {filteredJobs.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-sm text-ink-muted">
                    No matching recordings found for the current filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
