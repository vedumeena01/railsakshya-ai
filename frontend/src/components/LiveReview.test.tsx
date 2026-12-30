import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { INITIAL_DEMO_ANALYSES } from '../mocks/scenarios';
import { liveApiClient } from '../services/apiClient';
import type { AnalysisJobStatus, AnalysisResult, ReviewQuestion } from '../types/api';
import { LiveUpload } from './LiveUpload';
import { ReviewQuestions } from './ReviewQuestions';

const question: ReviewQuestion = {
  prompt: 'Was the private number said by the Gate Keeper 47 or 57?',
  recording_id: 'REC-1',
  event_id: 'REC-1.s3',
  field: 'pn',
  start_sec: 4,
  end_sec: 7,
  options: ['47', '57'],
  answers: { '47': { target_id: 'REC-1.s3', field: 'pn', value: '47' }, '57': { target_id: 'REC-1.s3', field: 'pn', value: '57' } },
  accepts_value: true,
  passage_id: 'REC-1.s3',
} as ReviewQuestion;

const analysis = (): AnalysisResult => {
  const base = INITIAL_DEMO_ANALYSES[0]!;
  const rule = { ...base.rule_evaluations[0]!, requires_human_review: true, question };
  return { ...base, rule_evaluations: [{ ...rule, rule_id: 'R02' }, { ...rule, rule_id: 'R08' }] };
};

afterEach(() => vi.restoreAllMocks());

describe('ReviewQuestions', () => {
  it('asks one question once, names the rules it decides, and needs a reviewer name', async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    render(<ReviewQuestions analysis={analysis()} onSubmitReview={save} />);
    expect(screen.getAllByText(question.prompt)).toHaveLength(1);
    expect(screen.getByText('Decides R02, R08')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '47' }));
    expect(screen.getByRole('alert')).toHaveTextContent(/enter your name/i);
    expect(save).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Your name'), { target: { value: 'Test Reviewer' } });
    fireEvent.click(screen.getByRole('button', { name: '47' }));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
    expect(save.mock.calls[0]![1]).toMatchObject({ decision: 'CORRECT_FIELDS', reviewer_name: 'Test Reviewer', answers: [question.answers['47']] });
  });

  it('lets the reviewer type what is said when no offered answer is right', async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    render(<ReviewQuestions analysis={analysis()} onSubmitReview={save} />);
    fireEvent.change(screen.getByLabelText('Your name'), { target: { value: 'Test Reviewer' } });
    expect(screen.getByRole('button', { name: 'Save these words' })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(`What is said: ${question.prompt}`), { target: { value: ' gate 27 closed\nprivate number 47 ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save these words' }));
    await waitFor(() => expect(save.mock.calls[0]![1].answers).toEqual([{ target_id: 'REC-1.s3', field: 'text', value: 'gate 27 closed\nprivate number 47' }]));
    fireEvent.click(screen.getByRole('button', { name: 'Nothing relevant is said' }));
    await waitFor(() => expect(save.mock.calls[1]![1].answers).toEqual([{ target_id: 'REC-1.s3', field: 'text', value: '-' }]));
  });

  it('shows the reason when an answer is refused', async () => {
    render(<ReviewQuestions analysis={analysis()} onSubmitReview={vi.fn().mockRejectedValue(new Error('Nothing was saved'))} />);
    fireEvent.change(screen.getByLabelText('Your name'), { target: { value: 'Test Reviewer' } });
    fireEvent.click(screen.getByRole('button', { name: '57' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Nothing was saved');
  });
});

describe('LiveUpload', () => {
  const job = (status: AnalysisJobStatus['status']): AnalysisJobStatus => ({ job_id: 'JOB-1', recording_id: 'REC-1', status, progress_pct: 10, stages: [], error: null, created_at: '', updated_at: '' }) as unknown as AnalysisJobStatus;

  it('sends station and time, follows the job, and reports when it is finished', async () => {
    const upload = vi.spyOn(liveApiClient, 'uploadRecording').mockResolvedValue({ recording_id: 'REC-1' } as never);
    vi.spyOn(liveApiClient, 'createJob').mockResolvedValue(job('queued'));
    vi.spyOn(liveApiClient, 'getJobStatus').mockResolvedValueOnce(job('processing')).mockResolvedValue(job('completed'));
    const finished = vi.fn();
    render(<LiveUpload selectedJobId="" onFinished={finished} />);
    const file = new File(['x'], 'call.wav', { type: 'audio/wav' });
    fireEvent.change(screen.getByLabelText(/Recording \(WAV/), { target: { files: [file] } });
    fireEvent.change(screen.getByLabelText('Station code'), { target: { value: ' DEMO ' } });
    fireEvent.change(screen.getByLabelText('Recording started at'), { target: { value: '2026-12-30T10:00:05' } });
    fireEvent.click(screen.getByRole('button', { name: 'Upload and analyse' }));
    await waitFor(() => expect(finished).toHaveBeenCalledWith('JOB-1'), { timeout: 4000 });
    const form = upload.mock.calls[0]![0] as FormData;
    expect(form.get('station_code')).toBe('DEMO');
    expect(form.get('recorded_at')).toBe(new Date('2026-12-30T10:00:05').toISOString());
  });

  it('shows the server message when an upload is refused', async () => {
    vi.spyOn(liveApiClient, 'uploadRecording').mockRejectedValue(new Error('This exact recording was already uploaded'));
    render(<LiveUpload selectedJobId="" onFinished={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/Recording \(WAV/), { target: { files: [new File(['x'], 'call.wav')] } });
    fireEvent.click(screen.getByRole('button', { name: 'Upload and analyse' }));
    expect(await screen.findByText(/already uploaded/)).toBeInTheDocument();
  });
});
