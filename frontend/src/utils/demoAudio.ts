import type { TranscriptSegment } from '../types/api';

/**
 * Generates an in-memory PCM WAV Blob with soft, speech-cadence-like tone envelopes
 * matching the transcript segment timestamps of a synthetic demo recording.
 *
 * This lets WaveSurfer render an authentic interactive waveform and seek cleanly
 * across speaker turns offline — with ZERO real railway recordings or external assets.
 * Clearly labelled in the UI as synthetic placeholder audio (not real voice speech).
 */
export function buildSyntheticWaveformWav(
  durationSec: number,
  segments: TranscriptSegment[],
  noiseLevel: 'LOW' | 'MODERATE' | 'HIGH' | 'SEVERE' = 'LOW',
): Blob {
  const sampleRate = 8000;
  const clampedDuration = Math.max(8, Math.min(durationSec || 60, 180));
  const numSamples = Math.floor(sampleRate * clampedDuration);
  const buffer = new ArrayBuffer(44 + numSamples * 2);
  const view = new DataView(buffer);

  const writeStr = (offset: number, str: string) => {
    for (let i = 0; i < str.length; i++) {
      view.setUint8(offset + i, str.charCodeAt(i));
    }
  };

  // RIFF / WAVE header
  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + numSamples * 2, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true); // PCM format
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true); // byte rate
  view.setUint16(32, 2, true); // block align
  view.setUint16(34, 16, true); // 16-bit
  writeStr(36, 'data');
  view.setUint32(40, numSamples * 2, true);

  const noiseAmp =
    noiseLevel === 'SEVERE'
      ? 0.22
      : noiseLevel === 'HIGH'
        ? 0.12
        : noiseLevel === 'MODERATE'
          ? 0.05
          : 0.012;

  // Deterministic pseudo-random generator for reproducible waveforms
  let seed = 1234567;
  const rand = () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646 - 0.5;
  };

  for (let i = 0; i < numSamples; i++) {
    const t = i / sampleRate;
    let sample = rand() * noiseAmp;

    for (const seg of segments) {
      if (t >= seg.start_sec && t <= seg.end_sec) {
        const localT = t - seg.start_sec;
        const segLen = Math.max(0.1, seg.end_sec - seg.start_sec);
        const fade = Math.min(1, localT / 0.15, (segLen - localT) / 0.15);
        // Subtle syllable-rate envelope so waveform bars mirror speaker turns clearly
        const syllable = 0.45 + 0.55 * Math.abs(Math.sin(2 * Math.PI * 3.1 * localT));
        const freq =
          seg.speaker_role === 'STATION_MASTER'
            ? 210
            : seg.speaker_role === 'GATE_KEEPER'
              ? 310
              : 260;
        const tone =
          0.32 * Math.sin(2 * Math.PI * freq * t) +
          0.12 * Math.sin(2 * Math.PI * freq * 1.5 * t);
        sample += tone * syllable * Math.max(0, fade);
      }
    }

    const clamped = Math.max(-0.98, Math.min(0.98, sample));
    view.setInt16(44 + i * 2, Math.floor(clamped * 32767), true);
  }

  return new Blob([buffer], { type: 'audio/wav' });
}
