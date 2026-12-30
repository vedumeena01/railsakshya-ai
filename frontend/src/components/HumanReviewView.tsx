import { useState } from 'react';
import { History, Lock, Send } from 'lucide-react';
import type {
  AnalysisResult,
  FieldCorrection,
  ReviewCreateRequest,
  ReviewDecision,
} from '../types/api';
import { formatDateTime } from '../utils/format';
import { VerdictBadge } from './StatusBadge';

interface HumanReviewViewProps {
  analysis: AnalysisResult;
  onSubmitReview: (jobId: string, payload: ReviewCreateRequest) => Promise<void>;
  signedInName?: string | null;
}

const DECISIONS: Array<{ value: ReviewDecision; label: string; help: string }> = [
  {
    value: 'ACCEPT_AI',
    label: 'Accept Machine Assessment',
    help: 'Confirm the tri-state machine outcome as accurate for offline audit.',
  },
  {
    value: 'CORRECT_FIELDS',
    label: 'Correct Extracted Field(s)',
    help: 'Record human-verified values alongside immutable original AI predictions.',
  },
  {
    value: 'MARK_UNCERTAIN',
    label: 'Mark Uncertain / Escalate Audio',
    help: 'Flag that audio quality is insufficient even for human verification.',
  },
  {
    value: 'ESCALATE_SAFETY',
    label: 'Escalate for Safety Inquiry',
    help: 'Queue for authorized South Coast Railway safety officer review.',
  },
];

export function HumanReviewView({ analysis, onSubmitReview, signedInName }: HumanReviewViewProps) {
  const firstTx = analysis.transactions[0];
  const [decision, setDecision] = useState<ReviewDecision>('ACCEPT_AI');
  const [typedName, setReviewerName] = useState('');
  const reviewerName = signedInName ?? typedName;
  const [reviewerRole, setReviewerRole] = useState('Safety Inspector (Offline Audit)');
  const [comment, setComment] = useState('');
  const [fieldName, setFieldName] = useState(firstTx?.fields[0]?.field_name ?? 'master_pn');
  const [correctedValue, setCorrectedValue] = useState('');
  const [correctionReason, setCorrectionReason] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const selectedOriginalField = firstTx?.fields.find((f) => f.field_name === fieldName);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (reviewerName.trim().length < 2) {
      setFormError('Reviewer name must be at least 2 characters.');
      return;
    }
    if (comment.trim().length < 3) {
      setFormError('Add a brief review comment (minimum 3 characters).');
      return;
    }

    const fieldCorrections: FieldCorrection[] = [];
    if (decision === 'CORRECT_FIELDS') {
      if (!firstTx) {
        setFormError('No extracted transaction exists to correct on this recording.');
        return;
      }
      if (!correctedValue.trim()) {
        setFormError('Enter the human-verified corrected value.');
        return;
      }
      fieldCorrections.push({
        transaction_id: firstTx.transaction_id,
        field_name: fieldName,
        original_value: selectedOriginalField?.value ?? selectedOriginalField?.raw_text ?? null,
        corrected_value: correctedValue.trim(),
        reason: correctionReason.trim() || undefined,
      });
    }

    setSubmitting(true);
    try {
      await onSubmitReview(analysis.job_id, {
        decision,
        reviewer_name: reviewerName.trim(),
        reviewer_role: reviewerRole.trim() || undefined,
        comment: comment.trim(),
        field_corrections: fieldCorrections.length > 0 ? fieldCorrections : undefined,
      });
      setComment('');
      setCorrectedValue('');
      setCorrectionReason('');
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to save review entry.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-5">
      {/* Left: Immutable Machine Snapshot + Form */}
      <div className="space-y-4 lg:col-span-3">
        <section className="rounded-lg border border-border-hairline bg-surface p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-hairline pb-3">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-teal-600" aria-hidden="true" />
              <h3 className="text-sm font-semibold text-ink">
                Original Machine Prediction (Immutable Snapshot)
              </h3>
            </div>
            <VerdictBadge verdict={analysis.overall_verdict} compact />
          </div>
          <p className="mt-2 text-xs text-ink-muted">
            Human decisions are stored as append-only audit entries. Original machine transcripts,
            extracted fields, and verdicts are never overwritten.
          </p>
          <dl className="mt-3 grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
            <div>
              <dt className="text-ink-muted">Job ID</dt>
              <dd className="font-mono font-semibold text-ink break-all">{analysis.job_id}</dd>
            </div>
            <div>
              <dt className="text-ink-muted">Rule Pack</dt>
              <dd className="font-mono font-medium text-ink-secondary">
                {analysis.rule_pack_version}
              </dd>
            </div>
            <div>
              <dt className="text-ink-muted">Review Status</dt>
              <dd className="font-semibold text-ink">
                {analysis.review_status.replace(/_/g, ' ')}
              </dd>
            </div>
            <div>
              <dt className="text-ink-muted">Data Origin</dt>
              <dd className="font-mono font-medium text-ink-secondary">{analysis.data_origin}</dd>
            </div>
          </dl>
        </section>

        <form
          onSubmit={(e) => void handleSubmit(e)}
          className="rounded-lg border border-border-hairline bg-surface p-5 space-y-4"
        >
          <h3 className="text-sm font-semibold text-ink">Record Human Review Disposition</h3>

          <fieldset className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <legend className="sr-only">Review decision</legend>
            {DECISIONS.map((opt) => (
              <label
                key={opt.value}
                className={`cursor-pointer rounded-md border p-3 text-xs transition ${
                  decision === opt.value
                    ? 'border-teal-600 bg-teal-50/70 dark:bg-teal-700/15'
                    : 'border-border-hairline hover:bg-surface-subtle/60'
                }`}
              >
                <div className="flex items-center gap-2 font-semibold text-ink">
                  <input
                    type="radio"
                    name="decision"
                    value={opt.value}
                    checked={decision === opt.value}
                    onChange={() => setDecision(opt.value)}
                    className="accent-teal-600"
                  />
                  {opt.label}
                </div>
                <p className="mt-1 pl-5 text-[11px] text-ink-muted">{opt.help}</p>
              </label>
            ))}
          </fieldset>

          {decision === 'CORRECT_FIELDS' && firstTx && (
            <div className="rounded-md border border-border-hairline bg-surface-subtle/60 p-3.5 space-y-3">
              <div className="text-xs font-semibold text-ink">
                Field Correction ({firstTx.transaction_id})
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <label className="block text-xs">
                  <span className="mb-1 block text-ink-secondary">Field</span>
                  <select
                    value={fieldName}
                    onChange={(e) => setFieldName(e.target.value)}
                    className="w-full rounded-md border border-border-hairline bg-surface px-2.5 py-1.5 text-xs text-ink"
                  >
                    {firstTx.fields.map((f) => (
                      <option key={f.field_name} value={f.field_name}>
                        {f.field_name} (AI: {f.value ?? f.raw_text ?? 'missing'})
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block text-xs">
                  <span className="mb-1 block text-ink-secondary">Corrected Value *</span>
                  <input
                    type="text"
                    value={correctedValue}
                    onChange={(e) => setCorrectedValue(e.target.value)}
                    placeholder="e.g. 408 or 12728"
                    className="w-full rounded-md border border-border-hairline bg-surface px-2.5 py-1.5 font-mono text-xs text-ink"
                  />
                </label>
                <label className="block text-xs">
                  <span className="mb-1 block text-ink-secondary">Reason (optional)</span>
                  <input
                    type="text"
                    value={correctionReason}
                    onChange={(e) => setCorrectionReason(e.target.value)}
                    placeholder="Heard clearly at 00:08"
                    className="w-full rounded-md border border-border-hairline bg-surface px-2.5 py-1.5 text-xs text-ink"
                  />
                </label>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="block text-xs">
              <span className="mb-1 block font-medium text-ink-secondary">Reviewer Name *</span>
              <input
                type="text"
                value={reviewerName}
                readOnly={Boolean(signedInName)}
                onChange={(e) => setReviewerName(e.target.value)}
                placeholder="e.g. A. Verma (Demo Reviewer)"
                className="w-full rounded-md border border-border-hairline bg-surface px-3 py-2 text-xs text-ink"
              />
            </label>
            <label className="block text-xs">
              <span className="mb-1 block font-medium text-ink-secondary">Role</span>
              <input
                type="text"
                value={reviewerRole}
                onChange={(e) => setReviewerRole(e.target.value)}
                className="w-full rounded-md border border-border-hairline bg-surface px-3 py-2 text-xs text-ink"
              />
            </label>
          </div>

          <label className="block text-xs">
            <span className="mb-1 block font-medium text-ink-secondary">Reviewer Comment *</span>
            <textarea
              rows={3}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="Document audio evidence supporting your decision..."
              className="w-full rounded-md border border-border-hairline bg-surface px-3 py-2 text-xs text-ink"
            />
          </label>

          {formError && (
            <div
              role="alert"
              className="rounded-md border border-status-fail-border bg-status-fail-bg px-3 py-2 text-xs text-status-fail-text"
            >
              {formError}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-2 rounded-md bg-navy-900 px-4 py-2 text-xs font-medium text-white transition hover:bg-navy-800 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" aria-hidden="true" />
            {submitting ? 'Saving...' : 'Append Review Entry'}
          </button>
        </form>
      </div>

      {/* Right: Append-Only Review History */}
      <aside className="rounded-lg border border-border-hairline bg-surface p-5 lg:col-span-2">
        <div className="mb-3 flex items-center gap-2 border-b border-border-hairline pb-3">
          <History className="h-4 w-4 text-teal-600" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-ink">
            Audit History ({analysis.review_history.length})
          </h3>
        </div>

        {analysis.review_history.length === 0 ? (
          <p className="text-xs text-ink-muted">
            No human review entries have been recorded yet for this job.
          </p>
        ) : (
          <ol className="space-y-3">
            {analysis.review_history.map((entry) => (
              <li
                key={entry.review_id}
                className="rounded-md border border-border-hairline bg-surface-subtle/50 p-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <span className="font-semibold text-ink">
                    {entry.decision.replace(/_/g, ' ')}
                  </span>
                  <span className="font-mono text-[10px] text-ink-muted">
                    {formatDateTime(entry.created_at)}
                  </span>
                </div>
                <div className="mt-0.5 text-[11px] text-ink-secondary">
                  {entry.reviewer_name}
                  {entry.reviewer_role ? ` · ${entry.reviewer_role}` : ''}
                </div>
                <p className="mt-1.5 text-ink">{entry.comment}</p>
                {entry.field_corrections && entry.field_corrections.length > 0 && (
                  <div className="mt-2 space-y-1 rounded border border-border-hairline bg-surface p-2 font-mono text-[10px]">
                    {entry.field_corrections.map((fc, idx) => (
                      <div key={idx}>
                        <span className="text-ink-muted">{fc.field_name}:</span>{' '}
                        <span className="line-through text-status-fail-text">
                          {fc.original_value ?? 'missing'}
                        </span>{' '}
                        → <span className="font-semibold text-status-pass-text">{fc.corrected_value}</span>
                      </div>
                    ))}
                  </div>
                )}
              </li>
            ))}
          </ol>
        )}
      </aside>
    </div>
  );
}
