import { useEffect, useRef, useState } from 'react';
import WaveSurfer from 'wavesurfer.js';
import { Pause, Play, RotateCcw, Volume2 } from 'lucide-react';
import { formatTime } from '../utils/format';

interface WaveformPlayerProps {
  audioSource: Blob | string | null;
  seekRequest: { timeSec: number; nonce: number } | null;
  isSyntheticPlaceholder: boolean;
  onTimeUpdate?: (timeSec: number) => void;
  disabledReason?: string;
}

const SPEEDS = [0.75, 1, 1.25, 1.5, 2] as const;

export function WaveformPlayer({
  audioSource,
  seekRequest,
  isSyntheticPlaceholder,
  onTimeUpdate,
  disabledReason,
}: WaveformPlayerProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const wsRef = useRef<WaveSurfer | null>(null);
  const [isReady, setIsReady] = useState(false);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [speed, setSpeed] = useState<number>(1);
  const [audioError, setAudioError] = useState<string | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !audioSource) {
      setIsReady(false);
      setIsPlaying(false);
      setCurrentTime(0);
      setDuration(0);
      return;
    }

    setAudioError(null);
    setIsReady(false);

    const isDark = document.documentElement.classList.contains('dark');
    const ws = WaveSurfer.create({
      container,
      height: 76,
      waveColor: isDark ? '#3a5475' : '#94a8c0',
      progressColor: '#0d7c7b',
      cursorColor: '#0b1f3a',
      barWidth: 2,
      barGap: 2,
      barRadius: 2,
      normalize: true,
      dragToSeek: true,
    });

    wsRef.current = ws;

    let objectUrl: string | null = null;
    if (audioSource instanceof Blob) {
      objectUrl = URL.createObjectURL(audioSource);
      ws.load(objectUrl).catch((err: unknown) => {
        setAudioError(
          err instanceof Error ? err.message : 'Unable to decode audio waveform.',
        );
      });
    } else {
      ws.load(audioSource).catch((err: unknown) => {
        setAudioError(
          err instanceof Error ? err.message : 'Unable to stream backend audio.',
        );
      });
    }

    ws.on('ready', () => {
      setIsReady(true);
      setDuration(ws.getDuration());
      ws.setPlaybackRate(speed);
    });

    ws.on('play', () => setIsPlaying(true));
    ws.on('pause', () => setIsPlaying(false));
    ws.on('finish', () => setIsPlaying(false));
    ws.on('timeupdate', (time: number) => {
      setCurrentTime(time);
      onTimeUpdate?.(time);
    });
    ws.on('error', (err: Error) => {
      setAudioError(err?.message || 'Audio playback error.');
    });

    const themeObserver = new MutationObserver(() => {
      const darkNow = document.documentElement.classList.contains('dark');
      ws.setOptions({
        waveColor: darkNow ? '#4d6b91' : '#94a8c0',
        cursorColor: darkNow ? '#7ce0b7' : '#0b1f3a',
      });
    });
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['class'],
    });

    return () => {
      themeObserver.disconnect();
      ws.destroy();
      wsRef.current = null;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
    // Intentionally recreate only when audioSource changes; speed updates separately.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [audioSource]);

  useEffect(() => {
    if (wsRef.current && isReady) {
      wsRef.current.setPlaybackRate(speed);
    }
  }, [speed, isReady]);

  useEffect(() => {
    if (!seekRequest || !wsRef.current || !isReady) return;
    const target = Math.max(0, Math.min(seekRequest.timeSec, duration || seekRequest.timeSec));
    wsRef.current.setTime(target);
    setCurrentTime(target);
    onTimeUpdate?.(target);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seekRequest, isReady, duration]);

  const togglePlay = () => {
    if (!wsRef.current || !isReady) return;
    wsRef.current.playPause();
  };

  const resetPlay = () => {
    if (!wsRef.current || !isReady) return;
    wsRef.current.setTime(0);
    setCurrentTime(0);
    onTimeUpdate?.(0);
  };

  if (!audioSource) {
    return (
      <div className="rounded-lg border border-border-hairline bg-surface-subtle p-5 text-sm text-ink-secondary">
        {disabledReason || 'No playable audio source is attached to this record.'}
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-border-hairline bg-surface p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-medium text-ink-secondary">
          <Volume2 className="h-4 w-4 text-teal-600" aria-hidden="true" />
          <span>Interactive Audio Waveform</span>
          {isSyntheticPlaceholder && (
            <span className="rounded border border-status-info-border bg-status-info-bg px-2 py-0.5 text-[11px] font-medium text-status-info-text">
              Synthetic placeholder tone — not real speech
            </span>
          )}
        </div>
        <div className="font-mono text-xs text-ink-secondary tabular-nums">
          {formatTime(currentTime)} / {formatTime(duration)}
        </div>
      </div>

      {audioError ? (
        <div
          role="alert"
          className="rounded-md border border-status-fail-border bg-status-fail-bg px-3 py-2 text-xs text-status-fail-text"
        >
          {audioError}
        </div>
      ) : (
        <div
          ref={containerRef}
          data-testid="waveform-container"
          className="min-h-[76px] w-full rounded bg-surface-subtle px-2 py-1"
          aria-label="Audio waveform visualization. Click anywhere to seek."
        />
      )}

      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={togglePlay}
            disabled={!isReady}
            className="inline-flex items-center gap-1.5 rounded-md bg-navy-900 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-navy-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isPlaying ? (
              <>
                <Pause className="h-3.5 w-3.5" aria-hidden="true" />
                Pause
              </>
            ) : (
              <>
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                Play
              </>
            )}
          </button>
          <button
            type="button"
            onClick={resetPlay}
            disabled={!isReady}
            className="inline-flex items-center gap-1 rounded-md border border-border-hairline bg-surface px-2.5 py-1.5 text-xs font-medium text-ink-secondary transition hover:bg-surface-subtle disabled:cursor-not-allowed disabled:opacity-50"
            aria-label="Restart audio from 00:00"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            Reset
          </button>
        </div>

        <div className="flex items-center gap-1.5" role="group" aria-label="Playback speed">
          <span className="mr-1 text-[11px] font-medium text-ink-muted">Speed</span>
          {SPEEDS.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setSpeed(s)}
              className={`rounded border px-2 py-1 font-mono text-[11px] font-medium transition ${
                speed === s
                  ? 'border-teal-600 bg-teal-600 text-white'
                  : 'border-border-hairline bg-surface text-ink-secondary hover:bg-surface-subtle'
              }`}
              aria-pressed={speed === s}
            >
              {s}x
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
