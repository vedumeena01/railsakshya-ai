import { useEffect, useState } from 'react';
import { liveApiClient } from '../services/apiClient';
import type { AnalysisJobStatus, DataOrigin } from '../types/api';
import { stationInName, timeInName } from '../utils/fileName';

interface LiveUploadProps {
  selectedJobId: string;
  onFinished: (jobId: string) => void;
  signedInName?: string | null;
}

interface Row {
  file: File;
  recordedAt: string;
}

const FIELD = 'mt-1 w-full rounded-md border border-border-hairline bg-surface px-2.5 py-1.5 text-xs text-ink';
const LABEL = 'text-xs font-medium text-ink-secondary';
const stageName = (s: string) => s.replace(/_/g, ' ').toLowerCase();
const isRunning = (j: AnalysisJobStatus) => j.status === 'queued' || j.status === 'processing';
const messageOf = (err: unknown, otherwise: string) => (err instanceof Error ? err.message : otherwise);

/** Upload for LIVE_API_MODE. Station and time let the backend link calls made in separate recordings. */
export function LiveUpload({ selectedJobId, onFinished, signedInName }: LiveUploadProps) {
  const [rows, setRows] = useState<Row[]>([]);
  const [station, setStation] = useState('');
  const [language, setLanguage] = useState('auto');
  const [origin, setOrigin] = useState<DataOrigin>('SYNTHETIC_DEMO');
  const [sent, setSent] = useState<string[]>([]);
  const [jobs, setJobs] = useState<AnalysisJobStatus[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const watched = (sent.length > 0 ? sent : [selectedJobId]).filter(Boolean).join(' ');

  useEffect(() => {
    if (!watched) return;
    const ids = watched.split(' ');
    let stopped = false;
    let timer = 0;
    let wasRunning = false;
    const poll = async () => {
      try {
        const next = await Promise.all(ids.map((id) => liveApiClient.getJobStatus(id)));
        if (stopped) return;
        setJobs(next);
        if (next.some(isRunning)) {
          wasRunning = true;
          timer = window.setTimeout(() => void poll(), 1000);
        } else if (wasRunning || sent.length > 0) {
          setSent([]);
          onFinished(ids[ids.length - 1]!);
        }
      } catch {
        if (!stopped) setJobs([]);
      }
    };
    void poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [watched, sent.length, onFinished]);

  const choose = (files: FileList | null) => {
    const chosen = [...(files ?? [])];
    setRows(chosen.map((file) => ({ file, recordedAt: timeInName(file.name) })));
    const found = chosen.map((f) => stationInName(f.name)).find(Boolean);
    if (found && !station.trim()) setStation(found);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    const started: string[] = [];
    const refused: Row[] = [];
    const problems: string[] = [];
    for (const row of rows) {
      try {
        const form = new FormData();
        form.append('file', row.file);
        form.append('language_hint', language);
        form.append('data_origin', origin);
        if (station.trim()) form.append('station_code', station.trim());
        if (row.recordedAt) form.append('recorded_at', new Date(row.recordedAt).toISOString());
        const rec = await liveApiClient.uploadRecording(form);
        started.push((await liveApiClient.createJob({ recording_id: rec.recording_id, language_hint: language })).job_id);
      } catch (err) {
        refused.push(row);
        problems.push(`${row.file.name}: ${messageOf(err, 'Upload failed.')}`);
      }
    }
    setErrors(problems);
    setRows(refused);
    if (started.length > 0) setSent(started);
    setBusy(false);
  };

  const running = jobs.filter(isRunning);
  const current = running.find((j) => j.status === 'processing') ?? running[0];
  const stage = current?.stages.find((s) => s.status === 'running');
  const progress = jobs.length ? Math.round(jobs.reduce((n, j) => n + (isRunning(j) ? j.progress_pct : 100), 0) / jobs.length) : 0;
  return (
    <section className="rounded-lg border border-border-hairline bg-surface p-4" aria-label="Upload a recording">
      <form onSubmit={(e) => void submit(e)}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6 lg:items-end">
          <label className={`${LABEL} lg:col-span-2`}>
            Recording (WAV, MP3, FLAC, OGG, M4A; up to 50 MB). You can choose several.
            <input type="file" multiple accept=".wav,.mp3,.flac,.ogg,.m4a" className={FIELD} onChange={(e) => choose(e.target.files)} />
          </label>
          <label className={LABEL}>
            Station code
            <input value={station} maxLength={20} className={FIELD} onChange={(e) => setStation(e.target.value)} />
          </label>
          <label className={LABEL}>
            Language
            <select value={language} className={FIELD} onChange={(e) => setLanguage(e.target.value)}>
              <option value="auto">Usual language of the station, or detect</option>
              <option value="te">Telugu, also with English words</option>
              <option value="hi">Hindi, also with English words</option>
              <option value="en">English only</option>
            </select>
          </label>
          <label className={LABEL}>
            Kind of data
            <select value={origin} className={FIELD} onChange={(e) => setOrigin(e.target.value as DataOrigin)}>
              <option value="SYNTHETIC_DEMO">Synthetic demonstration</option>
              <option value="LOCAL_TEST">Local test</option>
              <option value="AUTHORIZED_REAL">Authorised real recording</option>
            </select>
          </label>
          <button type="submit" disabled={rows.length === 0 || busy || running.length > 0} className="rounded-md bg-teal-600 px-4 py-2 text-xs font-semibold text-white disabled:opacity-50">
            {busy ? 'Uploading…' : rows.length > 1 ? `Upload and analyse ${rows.length} files` : 'Upload and analyse'}
          </button>
        </div>
        {rows.length > 0 && (
          <div className="mt-3 border-t border-border-hairline pt-3">
            <p className="text-xs text-ink-secondary">
              When did each recording start? Times found in a file name are filled in. <b>Check them:</b> the 110 to 130 second rule and the linking of calls depend on them.
            </p>
            <ul className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {rows.map((row, n) => (
                <li key={`${row.file.name}-${n}`}>
                  <label className={LABEL}>
                    <span className="block truncate font-mono" title={row.file.name}>{row.file.name}</span>
                    <input
                      type="datetime-local"
                      step={1}
                      aria-label={rows.length > 1 ? `Recording started at: ${row.file.name}` : 'Recording started at'}
                      value={row.recordedAt}
                      className={FIELD}
                      onChange={(e) => setRows(rows.map((r, i) => (i === n ? { ...r, recordedAt: e.target.value } : r)))}
                    />
                  </label>
                </li>
              ))}
            </ul>
          </div>
        )}
      </form>
      <div role="status" className="mt-3 text-xs text-ink-secondary">
        {errors.map((text) => (
          <p key={text} className="font-medium text-status-fail-text">{text}</p>
        ))}
        {current && (
          <p>
            {jobs.length > 1 && `${jobs.length - running.length} of ${jobs.length} finished. `}
            {current.status === 'queued' ? 'Waiting to start' : `Working: ${stageName(stage?.stage ?? '')}`} ({progress}%)
            <progress className="ml-2 align-middle" max={100} value={progress} aria-label="Analysis progress" />
          </p>
        )}
        {jobs.map(
          (job) =>
            job.status === 'failed' &&
            job.error && (
              <p key={job.job_id} className="font-medium text-status-fail-text">
                Analysis failed during {stageName(job.error.failed_stage ?? 'processing')}: {job.error.message}{' '}
                {job.error.retryable && (
                  <button type="button" className="underline" onClick={() => void liveApiClient.retryJob(job.job_id).then(() => setSent([job.job_id]))}>
                    Try again
                  </button>
                )}
              </p>
            ),
        )}
      </div>
      <AllCallsSupplied station={station} signedInName={signedInName} onDeclared={() => onFinished(selectedJobId)} />
    </section>
  );
}

/** A missing message is only reported once a person has said that no recording is missing. */
function AllCallsSupplied({ station, signedInName, onDeclared }: { station: string; signedInName?: string | null; onDeclared: () => void }) {
  const [code, setCode] = useState('');
  const [until, setUntil] = useState('');
  const [name, setName] = useState('');
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const where = (code || station).trim();
  const who = signedInName ?? name.trim();

  const declare = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setSaid(null);
    try {
      await liveApiClient.declareCoverage(where, { complete_until: new Date(until).toISOString(), declared_by: who });
      setSaid({ ok: true, text: `Recorded: ${who} says every call of ${where.toUpperCase()} up to this time was supplied. The affected recordings were judged again.` });
      onDeclared();
    } catch (err) {
      setSaid({ ok: false, text: messageOf(err, 'This was not saved.') });
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="mt-3 border-t border-border-hairline pt-3 text-xs text-ink-secondary">
      <summary className="cursor-pointer font-medium text-ink">Have all calls of a station been supplied?</summary>
      <p className="mt-2">
        A message that is not in the recordings, such as a Gate PN that was never given, is reported as a potential deviation only after somebody confirms that no recording is missing. Until then the system asks for a review.
      </p>
      <form onSubmit={(e) => void declare(e)} className="mt-2 grid gap-3 sm:grid-cols-2 lg:grid-cols-4 lg:items-end">
        <label className={LABEL}>
          Station of these calls
          <input value={code || station} maxLength={20} className={FIELD} onChange={(e) => setCode(e.target.value)} />
        </label>
        <label className={LABEL}>
          All calls are here up to
          <input type="datetime-local" step={1} value={until} className={FIELD} onChange={(e) => setUntil(e.target.value)} />
        </label>
        <label className={LABEL}>
          Confirmed by
          <input value={signedInName ?? name} readOnly={Boolean(signedInName)} maxLength={80} className={FIELD} onChange={(e) => setName(e.target.value)} />
        </label>
        <button type="submit" disabled={busy || !where || !until || who.length < 2} className="rounded-md border border-teal-600 px-4 py-2 text-xs font-semibold text-teal-700 disabled:opacity-50 dark:text-teal-500">
          All calls up to this time are here
        </button>
      </form>
      {said && <p role="status" className={`mt-2 font-medium ${said.ok ? 'text-status-pass-text' : 'text-status-fail-text'}`}>{said.text}</p>}
    </details>
  );
}
