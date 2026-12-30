import { useState } from 'react';
import { Clock, Languages, Radio, ShieldAlert } from 'lucide-react';
import type { ExtractedSpan, TranscriptSegment } from '../types/api';
import { formatConfidence, formatTime, speakerRoleLabel } from '../utils/format';
import { ConfidencePill } from './StatusBadge';

interface TranscriptPanelProps {
  segments: TranscriptSegment[];
  currentTimeSec: number;
  onSeek: (startSec: number) => void;
}

const SPAN_COLORS: Record<ExtractedSpan['field'], string> = {
  GATE_ID: 'bg-status-info-bg text-status-info-text border-status-info-border',
  TRAIN_NUMBER: 'bg-teal-50 text-teal-700 border-teal-600/40 dark:bg-teal-700/20 dark:text-teal-500',
  DIRECTION: 'bg-teal-50 text-teal-700 border-teal-600/40 dark:bg-teal-700/20 dark:text-teal-500',
  MASTER_PN: 'bg-status-warn-bg text-status-warn-text border-status-warn-border',
  GATE_PN: 'bg-status-pass-bg text-status-pass-text border-status-pass-border',
  ACTION: 'bg-surface-subtle text-ink border-border-hairline',
  DEPARTURE_NOTICE: 'bg-status-info-bg text-status-info-text border-status-info-border',
};

function renderHighlightedText(text: string, spans: ExtractedSpan[]) {
  if (spans.length === 0) return text;
  const sorted = [...spans]
    .filter((s) => s.start_char >= 0 && s.end_char <= text.length && s.end_char > s.start_char)
    .sort((a, b) => a.start_char - b.start_char);

  const nodes: React.ReactNode[] = [];
  let cursor = 0;

  for (const span of sorted) {
    if (span.start_char < cursor) continue;
    if (span.start_char > cursor) {
      nodes.push(<span key={`t-${cursor}`}>{text.slice(cursor, span.start_char)}</span>);
    }
    nodes.push(
      <mark
        key={`s-${span.start_char}-${span.field}`}
        title={`${span.field} → ${span.normalized_value} (${formatConfidence(span.confidence)})${span.alternatives.length ? ` | Alt: ${span.alternatives.join(', ')}` : ''}`}
        className={`rounded border px-1 py-0.5 font-medium ${SPAN_COLORS[span.field]}`}
      >
        {text.slice(span.start_char, span.end_char)}
      </mark>,
    );
    cursor = span.end_char;
  }

  if (cursor < text.length) {
    nodes.push(<span key={`t-end`}>{text.slice(cursor)}</span>);
  }
  return nodes;
}

export function TranscriptPanel({ segments, currentTimeSec, onSeek }: TranscriptPanelProps) {
  const [showGloss, setShowGloss] = useState(true);
  const hasGloss = segments.some((s) => Boolean(s.text_english_gloss));

  if (segments.length === 0) {
    return (
      <div className="rounded-lg border border-border-hairline bg-surface p-6 text-sm text-ink-secondary">
        No transcript segments are available for this recording.
      </div>
    );
  }

  return (
    <section className="rounded-lg border border-border-hairline bg-surface">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-hairline px-5 py-3.5">
        <div>
          <h3 className="text-sm font-semibold text-ink">
            Conversation Transcript & Speaker Attribution
          </h3>
          <p className="text-xs text-ink-muted">
            Click any timestamp to jump audio playback. Highlighted spans indicate extracted operational entities.
          </p>
        </div>
        {hasGloss && (
          <button
            type="button"
            onClick={() => setShowGloss((g) => !g)}
            className="inline-flex items-center gap-1.5 rounded-md border border-border-hairline bg-surface px-2.5 py-1 text-xs font-medium text-ink-secondary hover:bg-surface-subtle"
          >
            <Languages className="h-3.5 w-3.5 text-teal-600" aria-hidden="true" />
            {showGloss ? 'Hide English Gloss' : 'Show English Gloss'}
          </button>
        )}
      </div>

      <div className="divide-y divide-border-hairline">
        {segments.map((seg) => {
          const isActive = currentTimeSec >= seg.start_sec && currentTimeSec <= seg.end_sec;
          const roleBadgeCls =
            seg.speaker_role === 'STATION_MASTER'
              ? 'bg-navy-900 text-white'
              : seg.speaker_role === 'GATE_KEEPER'
                ? 'bg-teal-600 text-white'
                : 'bg-status-warn-bg text-status-warn-text border border-status-warn-border';

          return (
            <article
              key={seg.segment_id}
              className={`p-4 transition ${isActive ? 'bg-teal-50/60 dark:bg-teal-700/15' : ''}`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-semibold ${roleBadgeCls}`}>
                    <Radio className="h-3 w-3" aria-hidden="true" />
                    {speakerRoleLabel(seg.speaker_role)}
                  </span>
                  <span className="font-mono text-[11px] text-ink-muted">
                    {seg.speaker_label} · Role <ConfidencePill value={seg.role_confidence} />
                  </span>
                  <span className="rounded border border-border-hairline bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] uppercase text-ink-secondary">
                    {seg.language}
                  </span>
                  {seg.audio_quality_flag !== 'CLEAN' && (
                    <span className="inline-flex items-center gap-1 rounded border border-status-warn-border bg-status-warn-bg px-1.5 py-0.5 text-[10px] font-semibold text-status-warn-text">
                      <ShieldAlert className="h-3 w-3" aria-hidden="true" />
                      {seg.audio_quality_flag}
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  <span className="text-[11px] text-ink-muted">ASR</span>
                  <ConfidencePill value={seg.asr_confidence} />
                  <button
                    type="button"
                    onClick={() => onSeek(seg.start_sec)}
                    className="inline-flex items-center gap-1 rounded-md border border-border-hairline bg-surface px-2 py-1 font-mono text-[11px] font-medium text-teal-700 transition hover:border-teal-600 hover:bg-teal-50 dark:text-teal-500 tabular-nums"
                    aria-label={`Seek audio to ${formatTime(seg.start_sec)}`}
                  >
                    <Clock className="h-3 w-3" aria-hidden="true" />
                    {formatTime(seg.start_sec)} – {formatTime(seg.end_sec)}
                  </button>
                </div>
              </div>

              <p className="mt-2.5 text-sm leading-relaxed text-ink">
                {renderHighlightedText(seg.text_original, seg.extracted_spans)}
              </p>

              {showGloss && seg.text_english_gloss && (
                <p className="mt-1.5 border-l-2 border-teal-600/40 pl-3 text-xs italic text-ink-secondary">
                  English gloss (aid only): {seg.text_english_gloss}
                </p>
              )}

              {seg.extracted_spans.length > 0 && (
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {seg.extracted_spans.map((span, idx) => (
                    <span
                      key={`${seg.segment_id}-${idx}`}
                      className="rounded border border-border-hairline bg-surface-subtle px-2 py-0.5 font-mono text-[10px] text-ink-secondary"
                    >
                      {span.field}: <strong>{span.normalized_value}</strong>
                      {span.alternatives.length > 0 && ` (alt: ${span.alternatives.join('/')})`}
                    </span>
                  ))}
                </div>
              )}
            </article>
          );
        })}
      </div>
    </section>
  );
}
