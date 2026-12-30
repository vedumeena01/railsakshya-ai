import { useRef, useState } from 'react';
import { AlertCircle, CheckCircle2, FileAudio, RefreshCw, UploadCloud } from 'lucide-react';
import {
  ALLOWED_AUDIO_EXTENSIONS,
  MAX_AUDIO_SIZE_BYTES,
  type RuntimeMode,
} from '../config/runtime';
import type { AnalysisResult } from '../types/api';
import { computeSha256Hex, formatBytes } from '../utils/format';
import { VerdictBadge } from './StatusBadge';
import { WaveformPlayer } from './WaveformPlayer';

interface AudioAnalysisViewProps {
  mode: RuntimeMode;
  selectedAnalysis: AnalysisResult;
  allAnalyses: AnalysisResult[];
  audioSource: Blob | string | null;
  isSyntheticPlaceholder: boolean;
  seekRequest: { timeSec: number; nonce: number } | null;
  onTimeUpdate: (sec: number) => void;
  onUploadFile: (file: File, sha256: string, languageHint: string) => Promise<void>;
  onRetryFailedJob: (jobId: string) => Promise<void>;
  processingState: {
    active: boolean;
    progressPct: number;
    stageLabel: string;
    error: string | null;
  };
}

export function AudioAnalysisView({
  mode,
  selectedAnalysis,
  allAnalyses,
  audioSource,
  isSyntheticPlaceholder,
  seekRequest,
  onTimeUpdate,
  onUploadFile,
  onRetryFailedJob,
  processingState,
}: AudioAnalysisViewProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [uploadNotice, setUploadNotice] = useState<string | null>(null);
  const [languageHint, setLanguageHint] = useState('auto');

  const validateAndSubmit = async (file: File | undefined) => {
    setValidationError(null);
    setUploadNotice(null);
    if (!file) return;

    const lower = file.name.toLowerCase();
    const validExt = ALLOWED_AUDIO_EXTENSIONS.some((ext) => lower.endsWith(ext));
    if (!validExt) {
      setValidationError(
        `Unsupported file format "${file.name}". Allowed extensions: ${ALLOWED_AUDIO_EXTENSIONS.join(', ')}.`,
      );
      return;
    }
    if (file.size === 0) {
      setValidationError('Uploaded audio file is empty (0 bytes).');
      return;
    }
    if (file.size > MAX_AUDIO_SIZE_BYTES) {
      setValidationError(
        `File size ${formatBytes(file.size)} exceeds the proposed ${formatBytes(MAX_AUDIO_SIZE_BYTES)} limit.`,
      );
      return;
    }

    const arrayBuf = await file.arrayBuffer();
    const sha256 = await computeSha256Hex(arrayBuf);
    const dup = allAnalyses.find((a) => a.recording.sha256 === sha256);
    if (dup) {
      setUploadNotice(
        `Duplicate checksum detected (matches ${dup.job_id}). Record will still be flagged explicitly for review.`,
      );
    }

    await onUploadFile(file, sha256, languageHint);
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    void validateAndSubmit(file);
  };

  const rec = selectedAnalysis.recording;
  const metrics = selectedAnalysis.audio_metrics;

  return (
    <div className="space-y-5">
      {/* Header Metadata Card */}
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-lg border border-border-hairline bg-surface p-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-semibold text-teal-700 dark:text-teal-500">
              {selectedAnalysis.job_id}
            </span>
            <VerdictBadge verdict={selectedAnalysis.overall_verdict} compact />
            {selectedAnalysis.data_origin === 'SYNTHETIC_DEMO' && (
              <span className="rounded border border-status-info-border bg-status-info-bg px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-status-info-text">
                Synthetic Demo Data
              </span>
            )}
          </div>
          <h2 className="mt-1 truncate text-base font-semibold text-ink">{rec.filename}</h2>
          <p className="mt-0.5 text-xs text-ink-secondary">
            {selectedAnalysis.demo_note ?? selectedAnalysis.disclaimer}
          </p>
        </div>

        <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-xs sm:grid-cols-4">
          <div>
            <dt className="text-ink-muted">Size</dt>
            <dd className="font-mono font-medium text-ink">{formatBytes(rec.size_bytes)}</dd>
          </div>
          <div>
            <dt className="text-ink-muted">Sample Rate</dt>
            <dd className="font-mono font-medium text-ink">
              {rec.sample_rate_hz ? `${rec.sample_rate_hz / 1000} kHz` : '—'}
            </dd>
          </div>
          <div>
            <dt className="text-ink-muted">SNR</dt>
            <dd className="font-mono font-medium text-ink">
              {metrics?.snr_db !== null && metrics?.snr_db !== undefined
                ? `${metrics.snr_db} dB`
                : '—'}
            </dd>
          </div>
          <div>
            <dt className="text-ink-muted">Noise / Overlap</dt>
            <dd className="font-mono font-medium text-ink">
              {metrics
                ? `${metrics.noise_level} / ${metrics.overlap_ratio !== null ? `${Math.round(metrics.overlap_ratio * 100)}%` : '—'}`
                : '—'}
            </dd>
          </div>
        </dl>
      </div>

      {/* Warning banners for duplicate / truncated / failure */}
      {rec.duplicate_of && (
        <div className="flex items-start gap-2.5 rounded-lg border border-status-warn-border bg-status-warn-bg px-4 py-3 text-xs text-status-warn-text">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <div>
            <strong>Duplicate Recording Detected:</strong> SHA-256 matches{' '}
            <span className="font-mono font-semibold">{rec.duplicate_of}</span>. Held for
            confirmation so compliance counts are not inflated.
          </div>
        </div>
      )}

      {metrics?.truncated_tail_detected && (
        <div className="flex items-start gap-2.5 rounded-lg border border-status-warn-border bg-status-warn-bg px-4 py-3 text-xs text-status-warn-text">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <div>
            <strong>Incomplete / Truncated Recording:</strong> Audio terminates before expected
            confirmation. Inspect the adjacent voice-logger segment before concluding any omission.
          </div>
        </div>
      )}

      {selectedAnalysis.failure_detail && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-status-fail-border bg-status-fail-bg px-4 py-3 text-xs text-status-fail-text"
        >
          <div>
            <div className="font-semibold">
              Processing Failed ({selectedAnalysis.failure_detail.code} at{' '}
              {selectedAnalysis.failure_detail.failed_stage})
            </div>
            <p className="mt-0.5">{selectedAnalysis.failure_detail.message}</p>
          </div>
          {selectedAnalysis.failure_detail.retryable && (
            <button
              type="button"
              onClick={() => void onRetryFailedJob(selectedAnalysis.job_id)}
              className="inline-flex items-center gap-1.5 rounded-md border border-status-fail-border bg-surface px-3 py-1.5 text-xs font-medium text-ink transition hover:bg-surface-subtle"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry Job
            </button>
          )}
        </div>
      )}

      {/* Waveform Player */}
      <WaveformPlayer
        audioSource={audioSource}
        seekRequest={seekRequest}
        isSyntheticPlaceholder={isSyntheticPlaceholder}
        onTimeUpdate={onTimeUpdate}
        disabledReason={
          selectedAnalysis.overall_verdict === 'PROCESSING_FAILED'
            ? 'Waveform unavailable because audio decoding failed.'
            : 'No audio attached to this duplicate metadata stub.'
        }
      />

      {/* Upload & Validation Panel */}
      <section className="rounded-lg border border-border-hairline bg-surface p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-ink">
              Upload Recording for Analysis ({mode === 'DEMO_MODE' ? 'Local Demo Inspection' : 'Live Backend Upload'})
            </h3>
            <p className="text-xs text-ink-muted">
              Accepted: {ALLOWED_AUDIO_EXTENSIONS.join(', ')} (max {formatBytes(MAX_AUDIO_SIZE_BYTES)}).
              Files never leave your machine in DEMO_MODE.
            </p>
          </div>
          <label className="flex items-center gap-2 text-xs text-ink-secondary">
            <span>Language hint</span>
            <select
              value={languageHint}
              onChange={(e) => setLanguageHint(e.target.value)}
              className="rounded-md border border-border-hairline bg-surface px-2.5 py-1 text-xs text-ink"
            >
              <option value="auto">Auto-detect</option>
              <option value="te">Telugu (te)</option>
              <option value="hi">Hindi (hi)</option>
              <option value="en">English (en)</option>
              <option value="mixed">Code-switched</option>
            </select>
          </label>
        </div>

        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
          className={`flex flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-8 text-center transition ${
            dragActive
              ? 'border-teal-600 bg-teal-50/70'
              : 'border-border-hairline bg-surface-subtle/50 hover:border-teal-600/60'
          }`}
        >
          <UploadCloud className="mb-2 h-8 w-8 text-teal-600" aria-hidden="true" />
          <p className="text-sm font-medium text-ink">
            Drag and drop a voice logger recording here
          </p>
          <p className="mt-0.5 text-xs text-ink-muted">
            Use synthetic or explicitly authorized recordings only — never confidential live feeds.
          </p>
          <input
            ref={inputRef}
            type="file"
            data-testid="audio-file-input"
            accept=".wav,.mp3,.flac,.ogg,.m4a,audio/*"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              void validateAndSubmit(file);
              e.target.value = '';
            }}
          />
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            className="mt-4 inline-flex items-center gap-2 rounded-md border border-border-hairline bg-surface px-4 py-2 text-xs font-medium text-ink transition hover:border-teal-600 hover:bg-teal-50"
          >
            <FileAudio className="h-4 w-4 text-teal-600" aria-hidden="true" />
            Choose Audio File
          </button>
        </div>

        {validationError && (
          <div
            role="alert"
            className="mt-3 flex items-start gap-2 rounded-md border border-status-fail-border bg-status-fail-bg px-3 py-2 text-xs text-status-fail-text"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{validationError}</span>
          </div>
        )}

        {uploadNotice && (
          <div className="mt-3 flex items-start gap-2 rounded-md border border-status-warn-border bg-status-warn-bg px-3 py-2 text-xs text-status-warn-text">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{uploadNotice}</span>
          </div>
        )}

        {processingState.active && (
          <div className="mt-4 rounded-md border border-border-hairline bg-surface-subtle p-3">
            <div className="flex items-center justify-between text-xs font-medium text-ink">
              <span>{processingState.stageLabel}</span>
              <span className="font-mono tabular-nums">{processingState.progressPct}%</span>
            </div>
            <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-border-hairline">
              <div
                className="h-full rounded-full bg-teal-600 transition-all duration-200"
                style={{ width: `${processingState.progressPct}%` }}
              />
            </div>
          </div>
        )}

        {processingState.error && (
          <div
            role="alert"
            className="mt-3 flex items-start gap-2 rounded-md border border-status-fail-border bg-status-fail-bg px-3 py-2 text-xs text-status-fail-text"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{processingState.error}</span>
          </div>
        )}

        {!processingState.active && processingState.progressPct === 100 && !processingState.error && (
          <div className="mt-3 flex items-center gap-2 rounded-md border border-status-pass-border bg-status-pass-bg px-3 py-2 text-xs text-status-pass-text">
            <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>
              {mode === 'DEMO_MODE'
                ? 'Loaded locally for waveform inspection (no real AI transcription ran in DEMO_MODE).'
                : 'Recording queued and processed via backend API.'}
            </span>
          </div>
        )}
      </section>
    </div>
  );
}
