const LANGUAGE_LABELS: Record<string, string> = {
  hi: "Hindi",
  en: "English",
  mixed: "Hindi + English (Mixed)",
  auto: "Auto Multilingual",
  es: "Spanish",
  fr: "French",
  de: "German",
  mr: "Marathi",
  ta: "Tamil",
  te: "Telugu",
  bn: "Bengali",
  pa: "Punjabi",
  gu: "Gujarati",
  ur: "Urdu",
};

export function formatLanguageLabel(code: string | null | undefined): string {
  if (!code) return "Unknown";
  const normalized = code.trim().toLowerCase();
  return LANGUAGE_LABELS[normalized] ?? normalized.toUpperCase();
}

export function formatDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "00:00";
  const rounded = Math.floor(seconds);
  const mins = Math.floor(rounded / 60);
  const secs = rounded % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function formatTimestamp(isoString: string): string {
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return isoString;
  return parsed.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/**
 * Downsample mono Float32 audio from sourceRate to targetRate (16000 Hz)
 * and convert to little-endian PCM16 ArrayBuffer for WebSocket streaming.
 */
export function downsampleFloat32ToPcm16(
  input: Float32Array,
  sourceRate: number,
  targetRate = 16000
): ArrayBuffer {
  let samples: Float32Array;
  if (sourceRate === targetRate) {
    samples = input;
  } else {
    const ratio = sourceRate / targetRate;
    const outputLength = Math.max(1, Math.round(input.length / ratio));
    samples = new Float32Array(outputLength);
    for (let i = 0; i < outputLength; i++) {
      const exactIndex = i * ratio;
      const lower = Math.floor(exactIndex);
      const upper = Math.min(lower + 1, input.length - 1);
      const frac = exactIndex - lower;
      samples[i] = input[lower] * (1 - frac) + input[upper] * frac;
    }
  }

  const buffer = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buffer);
  for (let i = 0; i < samples.length; i++) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    const intSample = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
    view.setInt16(i * 2, Math.round(intSample), true);
  }
  return buffer;
}

export function computeAudioRms(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sumSq = 0;
  for (let i = 0; i < samples.length; i++) {
    sumSq += samples[i] * samples[i];
  }
  return Math.sqrt(sumSq / samples.length);
}
