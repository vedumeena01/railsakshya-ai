import { useRef, useState } from 'react';
import { liveApiClient } from '../services/apiClient';
import type { AnalysisResult, ReviewAnswer, ReviewCreateRequest, ReviewQuestion } from '../types/api';
import { formatTime, verdictLabel } from '../utils/format';

interface ReviewQuestionsProps {
  analysis: AnalysisResult;
  onSubmitReview: (jobId: string, payload: ReviewCreateRequest) => Promise<void>;
  signedInName?: string | null;
}

const BUTTON = 'rounded-md border border-border-hairline bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:border-teal-600 disabled:opacity-50';

/** The engine names the one doubt that decides each rule. The reviewer hears that clip and answers it. */
export function ReviewQuestions({ analysis, onSubmitReview, signedInName }: ReviewQuestionsProps) {
  const [typedName, setName] = useState('');
  const name = signedInName ?? typedName;
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [spoken, setSpoken] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const stopAt = useRef(0);
  const loaded = useRef('');

  const rules = analysis.reviewed?.rule_evaluations ?? analysis.rule_evaluations;
  const grouped = new Map<string, { question: ReviewQuestion; rules: string[] }>();
  for (const r of rules) {
    if (!r.question || !r.requires_human_review) continue;
    const key = `${r.question.prompt}|${r.question.recording_id}|${r.question.start_sec}`;
    const known = grouped.get(key);
    if (known) known.rules.push(r.rule_id);
    else grouped.set(key, { question: r.question, rules: [r.rule_id] });
  }
  const open = [...grouped.entries()];
  // Answers about a neighbouring call also lead to a new judgement; that is only worth a line when it changed something.
  const answered = analysis.reviewed && (analysis.review_history.length > 0 || analysis.reviewed.overall_verdict !== analysis.overall_verdict);
  if (open.length === 0 && !answered) return null;

  const play = async (q: ReviewQuestion) => {
    const player = audio.current;
    if (!player) return;
    try {
      if (loaded.current !== q.recording_id) {
        player.src = await liveApiClient.loadAudio(q.recording_id);
        await new Promise((done, failed) => {
          player.addEventListener('loadedmetadata', done, { once: true });
          player.addEventListener('error', failed, { once: true });
        });
        loaded.current = q.recording_id;
      }
    } catch {
      setError('The recording could not be played.');
      return;
    }
    player.currentTime = q.start_sec;
    stopAt.current = q.end_sec;
    await player.play();
  };

  const send = async (q: ReviewQuestion, answer: ReviewAnswer, words: string) => {
    if (name.trim().length < 2) {
      setError('Enter your name first. Every answer is recorded with the person who gave it.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmitReview(analysis.job_id, {
        decision: 'CORRECT_FIELDS',
        reviewer_name: name.trim(),
        comment: `${q.prompt} Answer: ${words}`,
        answers: [answer],
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The answer was not saved.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="mb-4 rounded-lg border border-border-hairline bg-surface p-4" aria-label="Questions to settle">
      <h2 className="text-sm font-semibold text-ink">{open.length ? `Questions to settle (${open.length})` : 'No open questions'}</h2>
      {answered && analysis.reviewed && (
        <p className="mt-1 text-xs text-ink-secondary">
          Machine: <b>{verdictLabel(analysis.overall_verdict)}</b>. After the answers: <b>{verdictLabel(analysis.reviewed.overall_verdict)}</b>. The machine result is kept unchanged.
        </p>
      )}
      <audio ref={audio} preload="none" onTimeUpdate={(e) => e.currentTarget.currentTime >= stopAt.current && e.currentTarget.pause()} />
      {open.length > 0 && (
        <label className="mt-3 block text-xs font-medium text-ink-secondary">
          Your name
          <input value={name} readOnly={Boolean(signedInName)} onChange={(e) => setName(e.target.value)} className="ml-2 rounded-md border border-border-hairline bg-surface px-2.5 py-1.5 text-xs text-ink" />
        </label>
      )}
      {error && <p role="alert" className="mt-2 text-xs font-medium text-status-fail-text">{error}</p>}
      <ul className="mt-3 space-y-3">
        {open.map(([key, { question: q, rules: ids }]) => (
          <li key={key} className="border-t border-border-hairline pt-3">
            <p className="text-sm text-ink">{q.prompt}</p>
            <p className="text-[11px] text-ink-muted">Decides {ids.join(', ')}</p>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <button type="button" className={BUTTON} onClick={() => void play(q)}>
                ▶ Play {formatTime(q.start_sec)} to {formatTime(q.end_sec)}
              </button>
              {Object.entries(q.answers).map(([words, answer]) => (
                <button key={words} type="button" disabled={busy} className={BUTTON} onClick={() => void send(q, answer, words)}>
                  {words}
                </button>
              ))}
              {q.accepts_value && q.event_id && (
                <>
                  <input aria-label={`Other answer: ${q.prompt}`} value={typed[key] ?? ''} placeholder="other" onChange={(e) => setTyped({ ...typed, [key]: e.target.value })} className="w-24 rounded-md border border-border-hairline bg-surface px-2 py-1.5 text-xs text-ink" />
                  <button type="button" disabled={busy || !(typed[key] ?? '').trim()} className={BUTTON} onClick={() => void send(q, { target_id: q.event_id!, field: q.field, value: (typed[key] ?? '').trim() }, (typed[key] ?? '').trim())}>
                    Save
                  </button>
                </>
              )}
            </div>
            <details className="mt-2 text-xs text-ink-secondary">
              <summary className="cursor-pointer">None of these is right? Type what is said</summary>
              <textarea aria-label={`What is said: ${q.prompt}`} rows={3} value={spoken[key] ?? ''} onChange={(e) => setSpoken({ ...spoken, [key]: e.target.value })} className="mt-1 block w-full rounded-md border border-border-hairline bg-surface p-2 text-sm text-ink" />
              <p className="mt-1">One message per line, in the language spoken. The passage is then read again from your words.</p>
              <div className="mt-1 flex flex-wrap gap-2">
                <button type="button" disabled={busy || !(spoken[key] ?? '').trim()} className={BUTTON} onClick={() => void send(q, { target_id: q.passage_id, field: 'text', value: (spoken[key] ?? '').trim() }, 'typed what is said')}>
                  Save these words
                </button>
                <button type="button" disabled={busy} className={BUTTON} onClick={() => void send(q, { target_id: q.passage_id, field: 'text', value: '-' }, 'nothing about train working is said')}>
                  Nothing relevant is said
                </button>
              </div>
            </details>
          </li>
        ))}
      </ul>
    </section>
  );
}
