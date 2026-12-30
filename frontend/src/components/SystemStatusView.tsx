import { AlertTriangle, CheckCircle2, RefreshCw, ServerOff, Shield } from 'lucide-react';
import { API_BASE_URL, type RuntimeMode } from '../config/runtime';
import type { RulePack, SystemStatus } from '../types/api';
import { formatDateTime } from '../utils/format';

interface SystemStatusViewProps {
  mode: RuntimeMode;
  onModeChange: (mode: RuntimeMode) => void;
  liveStatus: SystemStatus | null;
  liveError: string | null;
  rulePack: RulePack | null;
  onRefreshLive: () => void;
}

export function SystemStatusView({
  mode,
  onModeChange,
  liveStatus,
  liveError,
  rulePack,
  onRefreshLive,
}: SystemStatusViewProps) {
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-ink">System Status & Integration Control</h1>
          <p className="mt-1 text-sm text-ink-secondary">
            Switch explicitly between synthetic DEMO_MODE and the LIVE_API_MODE backend.
            Silent fallback is strictly disabled.
          </p>
        </div>
        {mode === 'LIVE_API_MODE' && (
          <button
            type="button"
            onClick={onRefreshLive}
            className="inline-flex items-center gap-1.5 rounded-md border border-border-hairline bg-surface px-3 py-2 text-xs font-medium text-ink hover:border-teal-600"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Re-check Backend
          </button>
        )}
      </div>

      {/* Explicit Mode Switch Card */}
      <section className="rounded-lg border border-border-hairline bg-surface p-5">
        <h2 className="text-sm font-semibold text-ink">Runtime Data Mode</h2>
        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <button
            type="button"
            onClick={() => onModeChange('DEMO_MODE')}
            className={`rounded-lg border p-4 text-left transition ${
              mode === 'DEMO_MODE'
                ? 'border-teal-600 bg-teal-50/70 dark:bg-teal-700/15'
                : 'border-border-hairline hover:bg-surface-subtle/60'
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="font-mono text-xs font-bold text-ink">DEMO_MODE</span>
              {mode === 'DEMO_MODE' && (
                <span className="rounded bg-teal-600 px-2 py-0.5 text-[10px] font-semibold text-white">
                  ACTIVE
                </span>
              )}
            </div>
            <p className="mt-1.5 text-xs text-ink-secondary">
              Loads 10 clearly labelled synthetic fixtures locally in browser memory. Zero backend
              calls, zero real railway audio, zero fake live-model status claims.
            </p>
          </button>

          <button
            type="button"
            onClick={() => onModeChange('LIVE_API_MODE')}
            className={`rounded-lg border p-4 text-left transition ${
              mode === 'LIVE_API_MODE'
                ? 'border-teal-600 bg-teal-50/70 dark:bg-teal-700/15'
                : 'border-border-hairline hover:bg-surface-subtle/60'
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="font-mono text-xs font-bold text-ink">LIVE_API_MODE</span>
              {mode === 'LIVE_API_MODE' && (
                <span className="rounded bg-navy-900 px-2 py-0.5 text-[10px] font-semibold text-white">
                  ACTIVE
                </span>
              )}
            </div>
            <p className="mt-1.5 text-xs text-ink-secondary">
              Connects to <span className="font-mono">{API_BASE_URL}</span> per{' '}
              <span className="font-mono">contracts/openapi.yaml</span>. Surfaces honest connection
              errors if offline — never substitutes demo data.
            </p>
          </button>
        </div>
      </section>

      {/* Honest Backend / Service Status */}
      {mode === 'DEMO_MODE' ? (
        <section className="rounded-lg border border-status-info-border bg-status-info-bg p-5 text-xs text-status-info-text space-y-2">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Shield className="h-4 w-4" aria-hidden="true" />
            Offline Demonstration Mode Active
          </div>
          <p>
            No live backend, BHASHINI Dhruva API key, diarization pipeline, or real ASR model is
            connected in DEMO_MODE. The folders <span className="font-mono">backend/</span>,{' '}
            <span className="font-mono">ai_engine/</span>, and{' '}
            <span className="font-mono">datasets/</span> hold the backend, engine and synthetic data.
          </p>
        </section>
      ) : liveError ? (
        <section
          role="alert"
          className="rounded-lg border border-status-fail-border bg-status-fail-bg p-5 text-xs text-status-fail-text space-y-2"
        >
          <div className="flex items-center gap-2 text-sm font-semibold">
            <ServerOff className="h-4 w-4" aria-hidden="true" />
            Backend Unavailable (No Silent Demo Fallback)
          </div>
          <p>{liveError}</p>
          <p className="text-ink-secondary">
            Recovery: Start the backend (scripts/start.ps1) on{' '}
            <span className="font-mono">{API_BASE_URL}</span> or switch explicitly back to{' '}
            <span className="font-mono">DEMO_MODE</span> above.
          </p>
        </section>
      ) : liveStatus ? (
        <section className="rounded-lg border border-border-hairline bg-surface p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-status-pass-text">
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              Connected to Backend ({liveStatus.api_version})
            </div>
            <span className="font-mono text-[11px] text-ink-muted">
              Checked {formatDateTime(liveStatus.checked_at)}
            </span>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {liveStatus.services.map((svc) => (
              <div
                key={svc.name}
                className="rounded-md border border-border-hairline bg-surface-subtle/50 p-3 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-ink">{svc.name}</span>
                  <span className="rounded border border-border-hairline bg-surface px-1.5 py-0.5 font-mono text-[10px]">
                    {svc.status}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-ink-secondary">{svc.detail}</p>
              </div>
            ))}
          </div>

          {liveStatus.models.length > 0 && (
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-muted">
                Loaded Models (Reported by Backend)
              </h3>
              <ul className="space-y-1.5 text-xs">
                {liveStatus.models.map((m) => (
                  <li
                    key={`${m.role}-${m.model_id}`}
                    className="flex flex-wrap items-center justify-between rounded border border-border-hairline px-3 py-2 font-mono"
                  >
                    <span>
                      {m.role}: <strong>{m.model_id}</strong> ({m.provider})
                    </span>
                    <span>{m.loaded ? 'LOADED' : 'NOT LOADED'}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {liveStatus.recent_errors.length > 0 && (
            <div className="rounded-md border border-status-warn-border bg-status-warn-bg p-3 text-xs text-status-warn-text">
              <div className="flex items-center gap-1.5 font-semibold">
                <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                Recent Backend Errors
              </div>
              <ul className="mt-1.5 space-y-1">
                {liveStatus.recent_errors.map((err, i) => (
                  <li key={i}>
                    <strong>{err.component}:</strong> {err.message} — <em>{err.recovery_hint}</em>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      ) : null}

      {/* Configurable Rule Pack Card */}
      {rulePack && (
        <section className="rounded-lg border border-border-hairline bg-surface p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-ink">Active Configurable Rule Pack</h2>
            <span className="rounded border border-status-warn-border bg-status-warn-bg px-2 py-0.5 text-[10px] font-semibold text-status-warn-text">
              {rulePack.approval_status.replace(/_/g, ' ')}
            </span>
          </div>
          <dl className="mt-3 grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
            <div className="rounded border border-border-hairline bg-surface-subtle/50 p-3">
              <dt className="text-ink-muted">Version</dt>
              <dd className="mt-0.5 font-mono font-semibold text-ink">{rulePack.version}</dd>
            </div>
            <div className="rounded border border-border-hairline bg-surface-subtle/50 p-3">
              <dt className="text-ink-muted">Initial PN Timing Window</dt>
              <dd className="mt-0.5 font-mono font-semibold text-ink">
                {rulePack.pn_interval_target_sec}s ± {rulePack.pn_interval_tolerance_sec}s (
                {rulePack.pn_interval_target_sec - rulePack.pn_interval_tolerance_sec}–
                {rulePack.pn_interval_target_sec + rulePack.pn_interval_tolerance_sec}s)
              </dd>
            </div>
            <div className="rounded border border-border-hairline bg-surface-subtle/50 p-3">
              <dt className="text-ink-muted">Departure Notice Mode</dt>
              <dd className="mt-0.5 font-mono font-semibold text-ink">
                {rulePack.departure_notice_mode.replace(/_/g, ' ')}
              </dd>
            </div>
          </dl>
        </section>
      )}
    </div>
  );
}
