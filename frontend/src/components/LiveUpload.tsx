import { useEffect, useState } from 'react';
import { liveApiClient } from '../services/apiClient';
import type { AnalysisJobStatus, DataOrigin } from '../types/api';

interface LiveUploadProps {
  selectedJobId: string;
  onFinished: (jobId: string) => void;
}

const FIELD = 'mt-1 w-full rounded-md border border-border-hairline bg-surface px-2.5 py-1.5 text-xs text-ink';
const stageName = (s: string) => s.replace(/_/g, ' ').toLowerCase();

/** Upload for LIVE_API_MODE. Station and time let the backend link calls made in separate recordings. */
export function LiveUpload({ selectedJobId, onFinished }: LiveUploadProps) {
  const [file, setFile] = useState<File | null>(null);
  const [station, setStation] = useState('');
  const [recordedAt, setRecordedAt] = useState('');
  const [language, setLanguage] = useState('auto');
  const [origin, setOrigin] = useState<DataOrigin>('SYNTHETIC_DEMO');
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<AnalysisJobStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const watched = jobId ?? selectedJobId;

  useEffect(() => {
    if (!watched) return;
    let stopped = false;
    let timer = 0;
    let wasRunning = false;
    const poll = async () => {
      try {
        const next = await liveApiClient.getJobStatus(watched);
        if (stopped) return;
        setJob(next);
        if (next.status === 'queued' || next.status === 'processing') {
          wasRunning = true;
          timer = window.setTimeout(() => void poll(), 1000);
        } else if (wasRunning || jobId) {
          setJobId(null);
          onFinished(watched);
        }
      } catch {
        if (!stopped) setJob(null);
      }
    };
    void poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [watched, jobId, onFinished]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('language_hint', language);
      form.append('data_origin', origin);
      if (station.trim()) form.append('station_code', station.trim());
      if (recordedAt) form.append('recorded_at', new Date(recordedAt).toISOString());
      const rec = await liveApiClient.uploadRecording(form);
      setJobId((await liveApiClient.createJob({ recording_id: rec.recording_id, language_hint: language })).job_id);
      setFile(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setBusy(false);
    }
  };

  const running = job?.status === 'queued' || job?.status === 'processing';
  const stage = job?.stages.find((s) => s.status === 'running');
  return (
    <section className="rounded-lg border border-border-hairline bg-surface p-4" aria-label="Upload a recording">
      <form onSubmit={(e) => void submit(e)} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6 lg:items-end">
        <label className="text-xs font-medium text-ink-secondary lg:col-span-2">
          Recording (WAV, MP3, FLAC, OGG, M4A; up to 50 MB)
          <input type="file" accept=".wav,.mp3,.flac,.ogg,.m4a" className={FIELD} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
        <label className="text-xs font-medium text-ink-secondary">
          Station code
          <input value={station} maxLength={20} className={FIELD} onChange={(e) => setStation(e.target.value)} />
        </label>
        <label className="text-xs font-medium text-ink-secondary">
          Recording started at
          <input type="datetime-local" step={1} value={recordedAt} className={FIELD} onChange={(e) => setRecordedAt(e.target.value)} />
        </label>
        <label className="text-xs font-medium text-ink-secondary">
          Language
          <select value={language} className={FIELD} onChange={(e) => setLanguage(e.target.value)}>
            <option value="auto">Detect (Telugu or Hindi)</option>
            <option value="te">Telugu</option>
            <option value="hi">Hindi</option>
            <option value="en">English</option>
          </select>
        </label>
        <label className="text-xs font-medium text-ink-secondary">
          Kind of data
          <select value={origin} className={FIELD} onChange={(e) => setOrigin(e.target.value as DataOrigin)}>
            <option value="SYNTHETIC_DEMO">Synthetic demonstration</option>
            <option value="LOCAL_TEST">Local test</option>
            <option value="AUTHORIZED_REAL">Authorised real recording</option>
          </select>
        </label>
        <button type="submit" disabled={!file || busy || running} className="rounded-md bg-teal-600 px-4 py-2 text-xs font-semibold text-white disabled:opacity-50">
          {busy ? 'Uploading…' : 'Upload and analyse'}
        </button>
      </form>
      <div role="status" className="mt-3 text-xs text-ink-secondary">
        {error && <p className="font-medium text-status-fail-text">{error}</p>}
        {running && job && (
          <p>
            {job.status === 'queued' ? 'Waiting to start' : `Working: ${stageName(stage?.stage ?? '')}`} ({job.progress_pct}%)
            <progress className="ml-2 align-middle" max={100} value={job.progress_pct} aria-label="Analysis progress" />
          </p>
        )}
        {job?.status === 'failed' && job.error && (
          <p className="font-medium text-status-fail-text">
            Analysis failed during {stageName(job.error.failed_stage ?? 'processing')}: {job.error.message}{' '}
            {job.error.retryable && (
              <button type="button" className="underline" onClick={() => void liveApiClient.retryJob(job.job_id).then(() => setJobId(job.job_id))}>
                Try again
              </button>
            )}
          </p>
        )}
      </div>
    </section>
  );
}
