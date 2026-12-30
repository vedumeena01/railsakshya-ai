import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AudioWaveform,
  FileText,
  GitBranch,
  LayoutDashboard,
  Menu,
  Moon,
  ShieldCheck,
  Sun,
  Table2,
  UserCheck,
  FileOutput,
  X,
  AlertTriangle,
} from 'lucide-react';
import {
  DEFAULT_RUNTIME_MODE,
  type RuntimeMode,
} from './config/runtime';
import {
  computeSummaryFromAnalyses,
  DEMO_DISCLAIMER,
  DEMO_RULE_PACK,
  INITIAL_DEMO_ANALYSES,
  toJobSummary,
} from './mocks/scenarios';
import { ApiClientError, getToken, liveApiClient, setToken } from './services/apiClient';
import type {
  AnalysisJobSummary,
  AnalysisResult,
  DashboardSummary,
  ReviewCreateRequest,
  ReviewEntry,
  RulePack,
  SystemStatus,
} from './types/api';
import { buildSyntheticWaveformWav } from './utils/demoAudio';
import { AudioAnalysisView } from './components/AudioAnalysisView';
import { CompliancePanel } from './components/CompliancePanel';
import { EvidenceTimeline } from './components/EvidenceTimeline';
import { HumanReviewView } from './components/HumanReviewView';
import { LiveUpload } from './components/LiveUpload';
import { OverviewView } from './components/OverviewView';
import { ReportExportView } from './components/ReportExportView';
import { ReviewQuestions } from './components/ReviewQuestions';
import { SignIn } from './components/SignIn';
import { StructuredInfoPanel } from './components/StructuredInfoPanel';
import { SystemStatusView } from './components/SystemStatusView';
import { TranscriptPanel } from './components/TranscriptPanel';
import { WaveformPlayer } from './components/WaveformPlayer';

type NavView =
  | 'overview'
  | 'audio'
  | 'transcript'
  | 'structured'
  | 'compliance'
  | 'timeline'
  | 'review'
  | 'report'
  | 'status';

const NAV_ITEMS: Array<{ id: NavView; label: string; icon: typeof LayoutDashboard; group: string }> = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard, group: 'Workspace' },
  { id: 'audio', label: 'Audio Analysis', icon: AudioWaveform, group: 'Inspection' },
  { id: 'transcript', label: 'Transcript', icon: FileText, group: 'Inspection' },
  { id: 'structured', label: 'Extracted Info', icon: Table2, group: 'Inspection' },
  { id: 'compliance', label: 'Compliance Rules', icon: ShieldCheck, group: 'Inspection' },
  { id: 'timeline', label: 'Evidence Timeline', icon: GitBranch, group: 'Inspection' },
  { id: 'review', label: 'Human Review', icon: UserCheck, group: 'Audit' },
  { id: 'report', label: 'Report Export', icon: FileOutput, group: 'Audit' },
  { id: 'status', label: 'System Status', icon: Activity, group: 'System' },
];

export function App() {
  const [mode, setMode] = useState<RuntimeMode>(DEFAULT_RUNTIME_MODE);
  const [activeView, setActiveView] = useState<NavView>('overview');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [darkMode, setDarkMode] = useState(false);

  // Demo state (isolated clearly from LIVE_API_MODE)
  const [demoAnalyses, setDemoAnalyses] = useState<AnalysisResult[]>(INITIAL_DEMO_ANALYSES);
  const [localAudioBlobs, setLocalAudioBlobs] = useState<Record<string, Blob>>({});

  // Live API state (never falls back silently to demo data!)
  const [liveSummary, setLiveSummary] = useState<DashboardSummary | null>(null);
  const [liveJobs, setLiveJobs] = useState<AnalysisJobSummary[]>([]);
  const [liveSelectedAnalysis, setLiveSelectedAnalysis] = useState<AnalysisResult | null>(null);
  const [liveStatus, setLiveStatus] = useState<SystemStatus | null>(null);
  const [liveRulePack, setLiveRulePack] = useState<RulePack | null>(null);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [needsSignIn, setNeedsSignIn] = useState(false);
  const [fetchedAudio, setFetchedAudio] = useState<{ recordingId: string; url: string } | null>(null);

  const [selectedJobId, setSelectedJobId] = useState<string>('DEMO-JOB-008');
  const [seekRequest, setSeekRequest] = useState<{ timeSec: number; nonce: number } | null>(null);
  const [currentTimeSec, setCurrentTimeSec] = useState(0);
  const [processingState, setProcessingState] = useState({
    active: false,
    progressPct: 0,
    stageLabel: '',
    error: null as string | null,
  });

  useEffect(() => {
    document.documentElement.classList.toggle('dark', darkMode);
  }, [darkMode]);

  const loadLiveData = useCallback(async () => {
    setLiveError(null);
    setNeedsSignIn(false);
    try {
      const [statusResp, summaryResp, jobsResp, ruleResp] = await Promise.all([
        liveApiClient.getSystemStatus(),
        liveApiClient.getDashboardSummary(),
        liveApiClient.listJobs(),
        liveApiClient.getRulePacks(),
      ]);
      setLiveStatus(statusResp);
      setLiveSummary(summaryResp);
      setLiveJobs(jobsResp.items);
      setLiveRulePack(ruleResp.rule_packs[0] ?? null);
      if (jobsResp.items[0] && !jobsResp.items.some((j) => j.job_id === selectedJobId)) {
        setSelectedJobId(jobsResp.items[0].job_id);
      }
    } catch (err) {
      setLiveStatus(null);
      setLiveSummary(null);
      setLiveJobs([]);
      setLiveSelectedAnalysis(null);
      setNeedsSignIn(err instanceof ApiClientError && err.status === 401);
      setLiveError(err instanceof Error ? err.message : 'Backend request failed.');
    }
  }, [selectedJobId]);

  const handleSignIn = (token: string | null) => {
    setToken(token);
    setLiveSelectedAnalysis(null);
    void loadLiveData();
  };
  const signedInName = mode === 'LIVE_API_MODE' ? (liveStatus?.signed_in?.name ?? null) : null;

  useEffect(() => {
    if (mode === 'LIVE_API_MODE') {
      void loadLiveData();
    }
  }, [mode, loadLiveData]);

  useEffect(() => {
    // Before the live list arrives the selection is still the demo record, which the backend does not know.
    if (mode !== 'LIVE_API_MODE' || !selectedJobId || selectedJobId.startsWith('DEMO-') || liveError) return;
    liveApiClient
      .getJobAnalysis(selectedJobId)
      .then((res) => setLiveSelectedAnalysis(res))
      .catch(() => setLiveSelectedAnalysis(null));
  }, [mode, selectedJobId, liveError]);

  const handleLiveFinished = useCallback(
    (jobId: string) => {
      setSelectedJobId(jobId);
      void loadLiveData();
      liveApiClient.getJobAnalysis(jobId).then(setLiveSelectedAnalysis, () => setLiveSelectedAnalysis(null));
    },
    [loadLiveData],
  );

  const demoSummary = useMemo(() => computeSummaryFromAnalyses(demoAnalyses), [demoAnalyses]);
  const demoJobs = useMemo(() => demoAnalyses.map(toJobSummary), [demoAnalyses]);

  const activeSummary = mode === 'DEMO_MODE' ? demoSummary : liveSummary;
  const activeJobs = mode === 'DEMO_MODE' ? demoJobs : liveJobs;

  const selectedAnalysis: AnalysisResult | null =
    mode === 'DEMO_MODE'
      ? demoAnalyses.find((a) => a.job_id === selectedJobId) ?? demoAnalyses[0] ?? null
      : liveSelectedAnalysis;

  const liveRecordingId = mode === 'LIVE_API_MODE' ? (liveSelectedAnalysis?.recording.recording_id ?? null) : null;
  useEffect(() => {
    if (!liveRecordingId || !getToken()) return;
    let url = '';
    let stopped = false;
    void liveApiClient.loadAudio(liveRecordingId).then(
      (found) => {
        url = found;
        if (stopped) URL.revokeObjectURL(found);
        else setFetchedAudio({ recordingId: liveRecordingId, url: found });
      },
      () => setFetchedAudio(null),
    );
    return () => {
      stopped = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [liveRecordingId]);

  const audioSource = useMemo<{ source: Blob | string | null; isPlaceholder: boolean }>(() => {
    if (!selectedAnalysis) return { source: null, isPlaceholder: false };
    if (mode === 'LIVE_API_MODE') {
      const id = selectedAnalysis.recording.recording_id;
      if (!getToken()) return { source: liveApiClient.getAudioUrl(id), isPlaceholder: false };
      return { source: fetchedAudio?.recordingId === id ? fetchedAudio.url : null, isPlaceholder: false };
    }
    const uploaded = localAudioBlobs[selectedAnalysis.recording.recording_id];
    if (uploaded) {
      return { source: uploaded, isPlaceholder: false };
    }
    if (
      selectedAnalysis.overall_verdict === 'PROCESSING_FAILED' ||
      selectedAnalysis.recording.duplicate_of
    ) {
      return { source: null, isPlaceholder: false };
    }
    const wav = buildSyntheticWaveformWav(
      selectedAnalysis.recording.duration_sec ?? 60,
      selectedAnalysis.transcript_segments,
      selectedAnalysis.audio_metrics?.noise_level ?? 'LOW',
    );
    return { source: wav, isPlaceholder: true };
  }, [mode, selectedAnalysis, localAudioBlobs, fetchedAudio]);

  const handleSeek = (sec: number) => {
    setSeekRequest({ timeSec: sec, nonce: Date.now() });
    setCurrentTimeSec(sec);
    if (activeView !== 'audio' && activeView !== 'transcript' && activeView !== 'timeline') {
      setActiveView('audio');
    }
  };

  const handleOpenJob = (jobId: string) => {
    setSelectedJobId(jobId);
    setCurrentTimeSec(0);
    setActiveView('audio');
  };

  const handleUploadFile = async (file: File, sha256: string, languageHint: string) => {
    setProcessingState({
      active: true,
      progressPct: 15,
      stageLabel: 'Validating audio container & SHA-256 checksum...',
      error: null,
    });

    // DEMO_MODE: honest local inspection (NO fake ASR transcript invented)
    await new Promise((r) => setTimeout(r, 250));
    setProcessingState({
      active: true,
      progressPct: 60,
      stageLabel: 'Preparing local waveform buffer (DEMO_MODE — no AI transcription)...',
      error: null,
    });
    await new Promise((r) => setTimeout(r, 250));

    const newRecId = `LOCAL-REC-${Date.now()}`;
    const newJobId = `LOCAL-JOB-${String(demoAnalyses.length + 1).padStart(3, '0')}`;
    const dupMatch = demoAnalyses.find((a) => a.recording.sha256 === sha256);

    const localRecord: AnalysisResult = {
      job_id: newJobId,
      scenario_label: 'Local Uploaded Audio (Pending Backend)',
      demo_note:
        'Loaded locally for waveform playback only. Use LIVE_API_MODE with the backend for speech recognition and rule evaluation.',
      recording: {
        recording_id: newRecId,
        filename: file.name,
        content_type: file.type || 'audio/wav',
        size_bytes: file.size,
        duration_sec: null,
        sample_rate_hz: null,
        channels: null,
        sha256,
        duplicate_of: dupMatch?.recording.recording_id ?? null,
        station_code: 'LOCAL',
        gate_id_hint: null,
        language_hint: languageHint,
        recorded_at: new Date().toISOString(),
        data_origin: 'LOCAL_TEST',
        uploaded_at: new Date().toISOString(),
      },
      rule_pack_version: DEMO_RULE_PACK.version,
      overall_verdict: 'REVIEW_REQUIRED',
      overall_confidence: null,
      confidence_level: 'LOW',
      model_provenance: {
        asr_provider: 'NONE (DEMO_MODE)',
        asr_model: 'not-executed',
        diarization_model: 'not-executed',
        rule_engine: 'not-executed',
        analyzed_at: new Date().toISOString(),
      },
      transcript_segments: [],
      transactions: [],
      rule_evaluations: [
        {
          rule_id: 'RL-LOCAL-PENDING',
          rule_name: 'Backend AI pipeline required for transcription & rule checks',
          category: 'EVIDENCE_QUALITY',
          status: 'INSUFFICIENT_EVIDENCE',
          severity: 'INFO',
          confidence: null,
          confidence_level: 'LOW',
          explanation:
            'File validated and loaded for local audio waveform playback. Real transcription requires LIVE_API_MODE backend.',
          transaction_id: 'LOCAL',
          evidence_segment_ids: [],
          requires_human_review: true,
        },
      ],
      evidence_timeline: [],
      review_status: 'PENDING',
      review_history: [],
      data_origin: 'LOCAL_TEST',
      disclaimer: DEMO_DISCLAIMER,
    };

    setLocalAudioBlobs((prev) => ({ ...prev, [newRecId]: file }));
    setDemoAnalyses((prev) => [localRecord, ...prev]);
    setSelectedJobId(newJobId);
    setProcessingState({
      active: false,
      progressPct: 100,
      stageLabel: 'Loaded locally',
      error: null,
    });
  };

  const handleRetryFailedJob = async (jobId: string) => {
    if (mode === 'LIVE_API_MODE') {
      await liveApiClient.retryJob(jobId);
      await loadLiveData();
      return;
    }
    setProcessingState({
      active: false,
      progressPct: 0,
      stageLabel: '',
      error:
        'Demo failure fixture stays failed until a real audio file is uploaded or LIVE_API_MODE backend retries the job.',
    });
  };

  const handleSubmitReview = async (jobId: string, payload: ReviewCreateRequest) => {
    if (mode === 'LIVE_API_MODE') {
      const entry = await liveApiClient.submitReview(jobId, payload);
      setLiveSelectedAnalysis((prev) =>
        prev && prev.job_id === jobId
          ? {
              ...prev,
              review_status:
                payload.decision === 'CORRECT_FIELDS'
                  ? 'CORRECTED'
                  : payload.decision === 'ESCALATE_SAFETY'
                    ? 'ESCALATED'
                    : 'ACCEPTED',
              review_history: [...prev.review_history, entry],
            }
          : prev,
      );
      setLiveSelectedAnalysis(await liveApiClient.getJobAnalysis(jobId));
      return;
    }

    setDemoAnalyses((prev) =>
      prev.map((item) => {
        if (item.job_id !== jobId) return item;
        const entry: ReviewEntry = {
          review_id: `REV-${Date.now()}`,
          job_id: jobId,
          decision: payload.decision,
          reviewer_name: payload.reviewer_name,
          reviewer_role: payload.reviewer_role ?? null,
          comment: payload.comment,
          machine_verdict_snapshot: item.overall_verdict,
          field_corrections: payload.field_corrections,
          created_at: new Date().toISOString(),
        };
        return {
          ...item,
          review_status:
            payload.decision === 'CORRECT_FIELDS'
              ? 'CORRECTED'
              : payload.decision === 'ESCALATE_SAFETY'
                ? 'ESCALATED'
                : payload.decision === 'MARK_UNCERTAIN'
                  ? 'PENDING'
                  : 'ACCEPTED',
          review_history: [...item.review_history, entry],
        };
      }),
    );
  };

  const isInspectionView =
    activeView !== 'overview' && activeView !== 'status';

  return (
    <div className="min-h-screen bg-canvas text-ink flex">
      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-navy-900 text-white transition-transform lg:static lg:translate-x-0 ${
          mobileNavOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
        aria-label="Primary navigation"
      >
        <div className="flex items-center justify-between border-b border-navy-800 px-5 py-4">
          <div>
            <div className="flex items-center gap-2">
              <div className="flex h-8 w-8 items-center justify-center rounded-md bg-teal-600 font-mono text-xs font-bold text-white">
                RS
              </div>
              <span className="text-base font-semibold tracking-tight">RailSakshya AI</span>
            </div>
            <p className="mt-1 text-[10px] font-medium uppercase tracking-wider text-slate-300">
              Every Conversation. Verifiable Evidence.
            </p>
          </div>
          <button
            type="button"
            className="rounded p-1 text-slate-300 hover:bg-navy-800 lg:hidden"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close navigation"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
          {['Workspace', 'Inspection', 'Audit', 'System'].map((group) => (
            <div key={group}>
              <div className="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-widest text-slate-400">
                {group}
              </div>
              <ul className="space-y-0.5">
                {NAV_ITEMS.filter((item) => item.group === group).map((item) => {
                  const Icon = item.icon;
                  const active = activeView === item.id;
                  return (
                    <li key={item.id}>
                      <button
                        type="button"
                        onClick={() => {
                          setActiveView(item.id);
                          setMobileNavOpen(false);
                        }}
                        className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-xs font-medium transition ${
                          active
                            ? 'bg-teal-600 text-white'
                            : 'text-slate-200 hover:bg-navy-800 hover:text-white'
                        }`}
                        aria-current={active ? 'page' : undefined}
                      >
                        <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                        <span>{item.label}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>

        <div className="border-t border-navy-800 px-4 py-3 text-[10px] leading-relaxed text-slate-300">
          Offline decision-support prototype only. Never issues operational railway commands.
          <br />
          Rule pack: <span className="font-mono text-white">{mode === 'DEMO_MODE' ? DEMO_RULE_PACK.version : (liveRulePack?.version ?? 'not loaded')}</span>
        </div>
      </aside>

      {/* Mobile backdrop */}
      {mobileNavOpen && (
        <button
          type="button"
          className="fixed inset-0 z-30 bg-black/40 lg:hidden"
          onClick={() => setMobileNavOpen(false)}
          aria-label="Dismiss menu backdrop"
        />
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Header */}
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-border-hairline bg-surface px-4 py-3 lg:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              className="rounded-md border border-border-hairline p-1.5 text-ink lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div>
              <div className="text-xs font-semibold text-ink">
                BHASHINI × South Coast Railway Safety Innovation Challenge
              </div>
              <div className="text-[11px] text-ink-muted">
                Non-Interlocked Level Crossing Gate Voice-Log Compliance Review
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {mode === 'LIVE_API_MODE' && liveStatus?.signed_in && (
              <span className="text-[11px] text-ink-secondary">
                {liveStatus.signed_in.name ?? 'Signed in'} ({liveStatus.signed_in.role}){' '}
                <button type="button" className="underline" onClick={() => handleSignIn(null)}>
                  Sign out
                </button>
              </span>
            )}
            <button
              type="button"
              onClick={() =>
                setMode((m) => (m === 'DEMO_MODE' ? 'LIVE_API_MODE' : 'DEMO_MODE'))
              }
              className={`rounded-md border px-2.5 py-1.5 font-mono text-[11px] font-semibold transition ${
                mode === 'DEMO_MODE'
                  ? 'border-status-info-border bg-status-info-bg text-status-info-text'
                  : 'border-navy-900 bg-navy-900 text-white'
              }`}
              title="Toggle runtime mode explicitly"
            >
              {mode === 'DEMO_MODE' ? 'DEMO MODE (Synthetic)' : 'LIVE API MODE'}
            </button>

            <button
              type="button"
              onClick={() => setDarkMode((d) => !d)}
              className="rounded-md border border-border-hairline bg-surface p-1.5 text-ink-secondary hover:bg-surface-subtle"
              aria-label={darkMode ? 'Switch to light mode' : 'Switch to dark mode'}
            >
              {darkMode ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </header>

        {/* Honest Mode Banner */}
        {mode === 'DEMO_MODE' ? (
          <div className="no-print border-b border-status-info-border bg-status-info-bg px-4 py-1.5 text-[11px] font-medium text-status-info-text lg:px-6">
            DEMONSTRATION DATA ACTIVE — All sample transcripts, timings, and counts are synthetic
            fixtures (<span className="font-mono">frontend/src/mocks/</span>). Switch to{' '}
            <span className="font-mono">LIVE_API_MODE</span> in System Status once the
            backend is running.
          </div>
        ) : (
          liveError && (
            <div
              role="alert"
              className="no-print flex items-center gap-2 border-b border-status-fail-border bg-status-fail-bg px-4 py-2 text-xs font-medium text-status-fail-text lg:px-6"
            >
              <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>LIVE_API_MODE error: {liveError}</span>
            </div>
          )
        )}

        {/* Content */}
        <main className="mx-auto w-full max-w-[1440px] flex-1 p-4 lg:p-6 space-y-5">
          {mode === 'LIVE_API_MODE' && needsSignIn && <SignIn onSignIn={handleSignIn} />}

          {/* Job Selector Strip on Inspection Views */}
          {isInspectionView && (
            <div className="no-print flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border-hairline bg-surface px-4 py-3">
              <div className="flex flex-wrap items-center gap-3">
                <h1 className="text-base font-semibold text-ink">
                  {NAV_ITEMS.find((n) => n.id === activeView)?.label}
                </h1>
                {activeJobs.length > 0 && (
                  <label className="flex flex-wrap items-center gap-2 text-xs font-medium text-ink-secondary">
                    <span className="sr-only">Active Recording</span>
                    <select
                      value={selectedJobId}
                      onChange={(e) => {
                        setSelectedJobId(e.target.value);
                        setCurrentTimeSec(0);
                      }}
                      className="max-w-[340px] rounded-md border border-border-hairline bg-surface px-2.5 py-1 font-mono text-xs text-ink"
                    >
                      {activeJobs.map((j) => (
                        <option key={j.job_id} value={j.job_id}>
                          {j.job_id} — {j.gate_ids.join('/') || 'N/A'} · {j.overall_verdict}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
              <div className="text-[11px] text-ink-muted">
                {mode === 'DEMO_MODE'
                  ? 'Switch recordings to inspect normal, noisy, overlap, multi-gate, truncated, duplicate, multilingual, and failure scenarios.'
                  : 'Choose a recording. Every page below shows that recording.'}
              </div>
            </div>
          )}

          {activeView === 'overview' && activeSummary && (
            <OverviewView
              summary={activeSummary}
              jobs={activeJobs}
              onOpenJob={handleOpenJob}
              onGoToUpload={() => setActiveView('audio')}
            />
          )}

          {activeView === 'overview' && mode === 'LIVE_API_MODE' && !activeSummary && (
            <SystemStatusView
              mode={mode}
              onModeChange={setMode}
              liveStatus={liveStatus}
              liveError={liveError}
              rulePack={liveRulePack}
              onRefreshLive={() => void loadLiveData()}
            />
          )}

          {activeView === 'audio' && mode === 'LIVE_API_MODE' && (
            <LiveUpload selectedJobId={activeJobs.length > 0 ? selectedJobId : ''} onFinished={handleLiveFinished} signedInName={signedInName} />
          )}

          {activeView === 'review' && mode === 'LIVE_API_MODE' && selectedAnalysis && (
            <ReviewQuestions key={selectedAnalysis.job_id} analysis={selectedAnalysis} onSubmitReview={handleSubmitReview} signedInName={signedInName} />
          )}

          {activeView === 'audio' && selectedAnalysis && (
            <AudioAnalysisView
              mode={mode}
              selectedAnalysis={selectedAnalysis}
              allAnalyses={mode === 'DEMO_MODE' ? demoAnalyses : []}
              audioSource={audioSource.source}
              isSyntheticPlaceholder={audioSource.isPlaceholder}
              seekRequest={seekRequest}
              onTimeUpdate={setCurrentTimeSec}
              onUploadFile={handleUploadFile}
              onRetryFailedJob={handleRetryFailedJob}
              processingState={processingState}
            />
          )}

          {activeView === 'transcript' && selectedAnalysis && (
            <div className="space-y-4">
              <WaveformPlayer
                audioSource={audioSource.source}
                seekRequest={seekRequest}
                isSyntheticPlaceholder={audioSource.isPlaceholder}
                onTimeUpdate={setCurrentTimeSec}
                disabledReason={
                  selectedAnalysis.overall_verdict === 'PROCESSING_FAILED'
                    ? 'Waveform unavailable because audio decoding failed.'
                    : 'No audio attached to this duplicate metadata stub.'
                }
              />
              <TranscriptPanel
                segments={selectedAnalysis.transcript_segments}
                currentTimeSec={currentTimeSec}
                onSeek={handleSeek}
              />
            </div>
          )}

          {activeView === 'structured' && selectedAnalysis && (
            <StructuredInfoPanel
              transactions={selectedAnalysis.transactions}
              onSeek={handleSeek}
            />
          )}

          {activeView === 'compliance' && selectedAnalysis && (
            <CompliancePanel
              rules={selectedAnalysis.rule_evaluations}
              rulePackVersion={selectedAnalysis.rule_pack_version}
              onSeek={handleSeek}
            />
          )}

          {activeView === 'timeline' && selectedAnalysis && (
            <div className="space-y-4">
              <WaveformPlayer
                audioSource={audioSource.source}
                seekRequest={seekRequest}
                isSyntheticPlaceholder={audioSource.isPlaceholder}
                onTimeUpdate={setCurrentTimeSec}
                disabledReason={
                  selectedAnalysis.overall_verdict === 'PROCESSING_FAILED'
                    ? 'Waveform unavailable because audio decoding failed.'
                    : 'No audio attached to this duplicate metadata stub.'
                }
              />
              <EvidenceTimeline
                nodes={selectedAnalysis.evidence_timeline}
                onSeek={handleSeek}
              />
            </div>
          )}

          {activeView === 'review' && selectedAnalysis && (
            <HumanReviewView
              analysis={selectedAnalysis}
              onSubmitReview={handleSubmitReview}
              signedInName={signedInName}
            />
          )}

          {activeView === 'report' && selectedAnalysis && (
            <ReportExportView analysis={selectedAnalysis} />
          )}

          {activeView === 'status' && (
            <SystemStatusView
              mode={mode}
              onModeChange={setMode}
              liveStatus={liveStatus}
              liveError={liveError}
              rulePack={mode === 'DEMO_MODE' ? DEMO_RULE_PACK : liveRulePack}
              onRefreshLive={() => void loadLiveData()}
            />
          )}

          {isInspectionView && !selectedAnalysis && (
            <div className="rounded-lg border border-border-hairline bg-surface p-6 text-sm text-ink-secondary">
              {mode === 'LIVE_API_MODE' && liveError
                ? liveError
                : 'Select a recording or switch to System Status to check backend connectivity.'}
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
