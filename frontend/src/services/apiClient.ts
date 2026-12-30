import { API_BASE_URL } from '../config/runtime';
import type {
  AnalysisJobStatus,
  AnalysisJobSummary,
  AnalysisResult,
  DashboardSummary,
  ErrorEnvelope,
  Recording,
  ReviewCreateRequest,
  ReviewEntry,
  RulePack,
  SystemStatus,
} from '../types/api';

export class ApiClientError extends Error {
  code: string;
  status: number;
  retryable: boolean;
  endpoint: string;

  constructor(opts: {
    code: string;
    message: string;
    status: number;
    retryable: boolean;
    endpoint: string;
  }) {
    super(opts.message);
    this.name = 'ApiClientError';
    this.code = opts.code;
    this.status = opts.status;
    this.retryable = opts.retryable;
    this.endpoint = opts.endpoint;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    throw new ApiClientError({
      code: 'BACKEND_UNAVAILABLE',
      message: `Cannot reach RailSakshya AI backend at ${API_BASE_URL}. Start it with scripts/start.ps1. Demo fallback is strictly disabled in LIVE_API_MODE. (${err instanceof Error ? err.message : 'Network error'})`,
      status: 0,
      retryable: true,
      endpoint: path,
    });
  }

  if (!response.ok) {
    let envelope: ErrorEnvelope | null = null;
    try {
      envelope = (await response.json()) as ErrorEnvelope;
    } catch {
      envelope = null;
    }
    throw new ApiClientError({
      code: envelope?.error?.code ?? `HTTP_${response.status}`,
      message:
        envelope?.error?.message ??
        `Backend returned HTTP ${response.status} for ${path}.`,
      status: response.status,
      retryable: envelope?.error?.retryable ?? response.status >= 500,
      endpoint: path,
    });
  }

  return (await response.json()) as T;
}

export const liveApiClient = {
  getSystemStatus: () => requestJson<SystemStatus>('/system/status'),
  getRulePacks: () =>
    requestJson<{ active_version: string; rule_packs: RulePack[] }>('/rule-packs'),
  getDashboardSummary: () => requestJson<DashboardSummary>('/dashboard/summary'),
  listJobs: () =>
    requestJson<{ items: AnalysisJobSummary[]; total: number; limit: number; offset: number }>(
      '/jobs?limit=100',
    ),
  getJobStatus: (jobId: string) =>
    requestJson<AnalysisJobStatus>(`/jobs/${encodeURIComponent(jobId)}`),
  getJobAnalysis: (jobId: string) =>
    requestJson<AnalysisResult>(`/jobs/${encodeURIComponent(jobId)}/analysis`),
  retryJob: (jobId: string) =>
    requestJson<AnalysisJobStatus>(`/jobs/${encodeURIComponent(jobId)}/retry`, {
      method: 'POST',
    }),
  uploadRecording: (formData: FormData) =>
    requestJson<Recording>('/recordings', {
      method: 'POST',
      body: formData,
    }),
  createJob: (payload: { recording_id: string; language_hint?: string }) =>
    requestJson<AnalysisJobStatus>('/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  submitReview: (jobId: string, body: ReviewCreateRequest) =>
    requestJson<ReviewEntry>(`/jobs/${encodeURIComponent(jobId)}/reviews`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  getAudioUrl: (recordingId: string) =>
    `${API_BASE_URL}/recordings/${encodeURIComponent(recordingId)}/audio`,
};
