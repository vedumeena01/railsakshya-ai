/**
 * Single explicit runtime mode switch for RailSakshya AI.
 *
 * - DEMO_MODE: Renders clearly labelled synthetic frontend fixtures (src/mocks/).
 * - LIVE_API_MODE: Calls the FastAPI backend strictly. NEVER silently falls back
 *   to DEMO_MODE fixtures when the backend is unavailable or returns an error.
 */
export type RuntimeMode = 'DEMO_MODE' | 'LIVE_API_MODE';

const envMode = import.meta.env.VITE_APP_MODE as string | undefined;

export const DEFAULT_RUNTIME_MODE: RuntimeMode =
  envMode === 'LIVE_API_MODE' ? 'LIVE_API_MODE' : 'DEMO_MODE';

export const API_BASE_URL: string =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, '') ||
  'http://localhost:8000/api/v1';

export const ALLOWED_AUDIO_EXTENSIONS = ['.wav', '.mp3', '.flac', '.ogg', '.m4a'] as const;
export const MAX_AUDIO_SIZE_BYTES = 50 * 1024 * 1024; // 50 MB (proposed contract limit)
export const RULE_PACK_DEFAULT_VERSION = 'scor-default-0.1.0-draft';
export const APP_VERSION = '1.0.0-v1';
