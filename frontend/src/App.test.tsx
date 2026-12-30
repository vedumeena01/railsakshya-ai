import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';
import App from './App';
import { INITIAL_DEMO_ANALYSES } from './mocks/scenarios';
import { buildReportJson, buildRulesCsv } from './utils/export';

// Mock WaveSurfer for jsdom (no Web Audio decoding in unit tests)
vi.mock('wavesurfer.js', () => ({
  default: {
    create: vi.fn(() => ({
      load: vi.fn().mockResolvedValue(undefined),
      on: vi.fn(),
      destroy: vi.fn(),
      getDuration: vi.fn(() => 120),
      setPlaybackRate: vi.fn(),
      setTime: vi.fn(),
      playPause: vi.fn(),
    })),
  },
}));

describe('RailSakshya AI Dashboard', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders overview metrics derived strictly from synthetic demo fixtures', () => {
    render(<App />);
    expect(screen.getByText('Compliance Overview')).toBeInTheDocument();
    expect(screen.getByText(/DEMONSTRATION DATA ACTIVE/i)).toBeInTheDocument();
    expect(screen.getByText('DEMO-JOB-001')).toBeInTheDocument();
    expect(screen.getByText('DEMO-JOB-008')).toBeInTheDocument();
    expect(screen.getByText('DEMO-JOB-010')).toBeInTheDocument();
  });

  it('filters recent jobs by search text and verdict dropdown', () => {
    render(<App />);
    const search = screen.getByPlaceholderText(/Search gate, train, ID/i);
    fireEvent.change(search, { target: { value: '99904' } });
    expect(screen.getByText('DEMO-JOB-008')).toBeInTheDocument();
    expect(screen.queryByText('DEMO-JOB-001')).not.toBeInTheDocument();

    fireEvent.change(search, { target: { value: '' } });
    const select = screen.getByLabelText(/Filter by verdict/i);
    fireEvent.change(select, { target: { value: 'PROCESSING_FAILED' } });
    expect(screen.getByText('DEMO-JOB-010')).toBeInTheDocument();
    expect(screen.queryByText('DEMO-JOB-001')).not.toBeInTheDocument();
  });

  it('opens multilingual Telugu/Hindi/English transcript and toggles English gloss', () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: /Transcript/i }));
    expect(screen.getByText(/గేట్, ట్రైన్/i)).toBeInTheDocument();
    expect(screen.getAllByText(/English gloss \(aid only\)/i).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole('button', { name: /Hide English Gloss/i }));
    expect(screen.queryByText(/English gloss \(aid only\)/i)).not.toBeInTheDocument();
  });

  it('rejects invalid audio file extension with a clear validation error', async () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: /Audio Analysis/i }));
    const fileInput = screen.getByTestId('audio-file-input');
    const badFile = new File(['hello'], 'notes.txt', { type: 'text/plain' });
    fireEvent.change(fileInput, { target: { files: [badFile] } });
    expect(await screen.findByRole('alert')).toHaveTextContent(/Unsupported file format/i);
  });

  it('appends human review entry while preserving immutable machine prediction snapshot', async () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: /Human Review/i }));
    expect(screen.getByText(/Original Machine Prediction \(Immutable Snapshot\)/i)).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText(/A\. Verma/i), {
      target: { value: 'R. Kumar' },
    });
    fireEvent.change(screen.getByPlaceholderText(/Document audio evidence/i), {
      target: { value: 'Verified digit transposition 74 vs 47 at 02:04.' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Append Review Entry/i }));

    expect(await screen.findByText(/Audit History \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Verified digit transposition 74 vs 47/i)).toBeInTheDocument();
    expect(screen.getByText(/R\. Kumar/i)).toBeInTheDocument();
  });

  it('shows honest error when LIVE_API_MODE backend is unreachable without silent fallback', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: /DEMO MODE \(Synthetic\)/i }));

    await waitFor(() => {
      expect(screen.getByText(/Backend Unavailable \(No Silent Demo Fallback\)/i)).toBeInTheDocument();
    });
    expect(screen.queryByText('DEMO-JOB-001')).not.toBeInTheDocument();
  });

  it('builds valid JSON and escaped CSV report exports labelled SYNTHETIC_DEMO', () => {
    const sample = INITIAL_DEMO_ANALYSES.find((a) => a.job_id === 'DEMO-JOB-008')!;
    const jsonParsed = JSON.parse(buildReportJson(sample));
    expect(jsonParsed.data_origin).toBe('SYNTHETIC_DEMO');
    expect(jsonParsed.analysis.job_id).toBe('DEMO-JOB-008');

    const csv = buildRulesCsv(sample);
    expect(csv).toContain('SYNTHETIC_DEMO');
    expect(csv).toContain('RL-PN-MATCH-001');
    expect(csv).toContain('RL-DEP-ASSURE-001');
  });

  it('displays corrupted audio failure and retry button on DEMO-JOB-010', () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: /Audio Analysis/i }));
    const picker = screen.getByDisplayValue(/DEMO-JOB-008/i);
    fireEvent.change(picker, { target: { value: 'DEMO-JOB-010' } });
    expect(screen.getByText(/Processing Failed \(AUDIO_DECODE_ERROR/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Retry Job/i })).toBeInTheDocument();
  });

  it('suppresses automatic deviation on noisy low-confidence recording DEMO-JOB-003', () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: /Compliance Rules/i }));
    const picker = screen.getByDisplayValue(/DEMO-JOB-008/i);
    fireEvent.change(picker, { target: { value: 'DEMO-JOB-003' } });
    expect(screen.getByText(/blocked automatic violation flagging/i)).toBeInTheDocument();
  });

  it('renders Evidence Timeline and Report Export screens cleanly', () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: /Evidence Timeline/i }));
    expect(screen.getByText(/Chain-of-Evidence Pipeline/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Report Export/i }));
    expect(screen.getByText(/SYNTHETIC DEMONSTRATION REPORT/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Export JSON/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Export CSV/i })).toBeInTheDocument();
  });
});
