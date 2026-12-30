import { ArrowRight, AudioWaveform, FileCheck2, FileText, GitCommitHorizontal, ShieldCheck } from 'lucide-react';
import type { EvidenceTimelineNode } from '../types/api';
import { formatTime } from '../utils/format';

interface EvidenceTimelineProps {
  nodes: EvidenceTimelineNode[];
  onSeek: (startSec: number) => void;
}

const STAGE_ORDER: EvidenceTimelineNode['stage'][] = [
  'AUDIO',
  'TRANSCRIPT',
  'EVENT',
  'RULE',
  'EVIDENCE',
];

const STAGE_META: Record<
  EvidenceTimelineNode['stage'],
  { label: string; icon: typeof AudioWaveform }
> = {
  AUDIO: { label: 'Audio', icon: AudioWaveform },
  TRANSCRIPT: { label: 'Transcript', icon: FileText },
  EVENT: { label: 'Extracted Event', icon: GitCommitHorizontal },
  RULE: { label: 'Rule Check', icon: ShieldCheck },
  EVIDENCE: { label: 'Evidence Verdict', icon: FileCheck2 },
};

const NODE_COLORS: Record<EvidenceTimelineNode['status'], string> = {
  NORMAL: 'border-border-hairline bg-surface',
  PASS: 'border-status-pass-border bg-status-pass-bg',
  WARNING: 'border-status-warn-border bg-status-warn-bg',
  DEVIATION: 'border-status-fail-border bg-status-fail-bg',
  UNCERTAIN: 'border-status-warn-border bg-status-warn-bg',
};

export function EvidenceTimeline({ nodes, onSeek }: EvidenceTimelineProps) {
  if (nodes.length === 0) {
    return (
      <div className="rounded-lg border border-border-hairline bg-surface p-6 text-sm text-ink-secondary">
        No timeline nodes were generated for this recording (e.g., processing failed before extraction).
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-border-hairline bg-surface p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-ink">
            Chain-of-Evidence Pipeline
          </h3>
          <p className="text-xs text-ink-muted">
            Click any linked node to jump the audio player directly to its supporting timestamp.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1 text-[11px] font-medium text-ink-secondary">
          {STAGE_ORDER.map((stage, idx) => (
            <span key={stage} className="inline-flex items-center gap-1">
              <span>{STAGE_META[stage].label}</span>
              {idx < STAGE_ORDER.length - 1 && (
                <ArrowRight className="h-3 w-3 text-ink-muted" aria-hidden="true" />
              )}
            </span>
          ))}
        </div>
      </div>

      <ol className="relative space-y-3 border-l-2 border-border-hairline pl-5">
        {nodes.map((node) => {
          const Meta = STAGE_META[node.stage];
          const Icon = Meta.icon;
          return (
            <li key={node.node_id} className="relative">
              <span
                className="absolute -left-[29px] top-3 flex h-4 w-4 items-center justify-center rounded-full border-2 border-teal-600 bg-surface"
                aria-hidden="true"
              />
              <button
                type="button"
                onClick={() => onSeek(node.start_sec)}
                className={`w-full rounded-lg border p-3.5 text-left transition hover:border-teal-600 ${NODE_COLORS[node.status]}`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Icon className="h-4 w-4 text-teal-600" aria-hidden="true" />
                    <span className="rounded bg-surface px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-ink-secondary border border-border-hairline">
                      {Meta.label}
                    </span>
                    <span className="text-sm font-semibold text-ink">{node.label}</span>
                  </div>
                  <span className="rounded bg-surface px-2 py-0.5 font-mono text-[11px] font-medium text-ink-secondary border border-border-hairline tabular-nums">
                    {formatTime(node.start_sec)} → {formatTime(node.end_sec)}
                  </span>
                </div>
                <p className="mt-1.5 text-xs text-ink-secondary">{node.detail}</p>
              </button>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
