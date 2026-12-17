import { useEffect, useRef, useState } from "react";
import {
  Check,
  Copy,
  Globe2,
  Layers,
  Loader2,
  Mic,
  RotateCcw,
  Save,
  Sparkles,
  Square,
  Type,
} from "lucide-react";

import type { RealtimeTranscriptionState } from "../hooks/useRealtimeTranscription";
import { formatDuration, formatLanguageLabel } from "../utils/format";

interface LiveRecorderPanelProps {
  realtime: RealtimeTranscriptionState;
  onManualSave: (payload: {
    title?: string;
    full_text: string;
    primary_language?: string | null;
    detected_languages: string[];
    duration_seconds: number;
    stt_provider?: string;
  }) => Promise<void>;
}

const LANGUAGE_MODES = [
  { value: "auto", label: "Auto", hint: "Hindi + English" },
  { value: "hi", label: "हिन्दी", hint: "Hindi" },
  { value: "en", label: "English", hint: "English" },
];

const WAVE_BARS = 40;
const IDLE_WAVE = Array.from({ length: WAVE_BARS }, (_, i) => 0.06 + 0.04 * Math.sin(i / 2.2) ** 2);

const STATE_STYLES: Record<string, { chip: string; dot: string; label: string }> = {
  recording: {
    chip: "bg-rose-500/15 text-rose-200 ring-rose-500/40",
    dot: "bg-rose-400 animate-pulse",
    label: "Recording",
  },
  connecting: {
    chip: "bg-amber-500/15 text-amber-200 ring-amber-500/40",
    dot: "bg-amber-400 animate-pulse",
    label: "Connecting",
  },
  finalizing: {
    chip: "bg-amber-500/15 text-amber-200 ring-amber-500/40",
    dot: "bg-amber-400 animate-pulse",
    label: "Finalizing",
  },
  error: {
    chip: "bg-rose-500/15 text-rose-200 ring-rose-500/40",
    dot: "bg-rose-400",
    label: "Error",
  },
  idle: {
    chip: "bg-white/5 text-slate-300 ring-white/10",
    dot: "bg-slate-400",
    label: "Idle",
  },
};

export function LiveRecorderPanel({ realtime, onManualSave }: LiveRecorderPanelProps) {
  const [title, setTitle] = useState("");
  const [languageMode, setLanguageMode] = useState("auto");
  const [autoSave, setAutoSave] = useState(true);
  const [copied, setCopied] = useState(false);
  const [savingManual, setSavingManual] = useState(false);
  const [levels, setLevels] = useState<number[]>(IDLE_WAVE);
  const transcriptRef = useRef<HTMLDivElement | null>(null);

  const isRecording = realtime.connectionState === "recording";
  const isConnecting = realtime.connectionState === "connecting";
  const isFinalizing = realtime.connectionState === "finalizing";
  const isBusy = isRecording || isConnecting || isFinalizing;
  const stateStyle = STATE_STYLES[realtime.connectionState] ?? STATE_STYLES.idle;

  // Rolling microphone level history drives the live waveform.
  useEffect(() => {
    if (!isRecording) {
      setLevels(IDLE_WAVE);
      return;
    }
    setLevels((prev) => [...prev.slice(1), Math.max(0.05, Math.min(1, realtime.rmsLevel * 1.6))]);
  }, [isRecording, realtime.rmsLevel]);

  // Keep the newest words in view while streaming.
  useEffect(() => {
    const el = transcriptRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [realtime.committedText, realtime.interimText]);

  const handleToggleRecording = async () => {
    if (isRecording) {
      realtime.stopRecording(autoSave);
      return;
    }
    if (isBusy) return;
    await realtime.startRecording({
      title: title.trim() || undefined,
      language: languageMode,
      autoSave,
    });
  };

  const handleCopy = async () => {
    if (!realtime.fullText) return;
    try {
      await navigator.clipboard.writeText(realtime.fullText);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard failure
    }
  };

  const handleSaveSnapshot = async () => {
    if (!realtime.fullText.trim() || savingManual) return;
    setSavingManual(true);
    try {
      await onManualSave({
        title: title.trim() || undefined,
        full_text: realtime.fullText,
        primary_language: realtime.primaryLanguage,
        detected_languages: realtime.detectedLanguages,
        duration_seconds: realtime.durationSeconds,
        stt_provider: realtime.activeProvider || "faster_whisper",
      });
    } finally {
      setSavingManual(false);
    }
  };

  const wordCount = realtime.fullText.trim()
    ? realtime.fullText.trim().split(/\s+/).length
    : 0;
  const hasTranscript = Boolean(realtime.committedText || realtime.interimText);

  const buttonLabel = isConnecting
    ? "Connecting..."
    : isFinalizing
      ? "Finalizing..."
      : isRecording
        ? "Stop Recording"
        : "Start Recording";

  return (
    <section className="glass-panel animate-fade-up flex flex-col rounded-3xl p-5 sm:p-6">
      {/* Title row */}
      <div className="mb-5 flex items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <Sparkles className="h-4 w-4 text-fuchsia-300" />
            Live Speech Studio
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            Speak naturally in Hindi, English, or mixed Hinglish
          </p>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold tracking-wide uppercase ring-1 ${stateStyle.chip}`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${stateStyle.dot}`} />
          {stateStyle.label}
        </span>
      </div>

      {/* Session setup */}
      <div className="mb-5 grid gap-4">
        <div>
          <label
            htmlFor="session-title"
            className="mb-1.5 block text-[11px] font-semibold tracking-wider text-slate-400 uppercase"
          >
            Session Title (optional)
          </label>
          <input
            id="session-title"
            type="text"
            maxLength={255}
            disabled={isBusy}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g., Product Standup Hinglish"
            className="w-full rounded-xl border border-white/10 bg-slate-950/70 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 transition focus:border-indigo-400/60 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none disabled:opacity-60"
          />
        </div>

        <div>
          <span
            id="language-mode-label"
            className="mb-1.5 block text-[11px] font-semibold tracking-wider text-slate-400 uppercase"
          >
            Language Mode
          </span>
          <div
            role="radiogroup"
            aria-labelledby="language-mode-label"
            className="grid grid-cols-3 gap-1 rounded-xl border border-white/10 bg-slate-950/70 p-1"
          >
            {LANGUAGE_MODES.map((opt) => {
              const active = languageMode === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  disabled={isBusy}
                  onClick={() => setLanguageMode(opt.value)}
                  className={`flex flex-col items-center rounded-lg px-2 py-1.5 transition disabled:cursor-not-allowed ${
                    active
                      ? "bg-gradient-to-br from-indigo-500/90 to-violet-500/90 text-white shadow-md shadow-indigo-500/20"
                      : "text-slate-300 hover:bg-white/5 disabled:opacity-50"
                  }`}
                >
                  <span className="text-sm font-semibold">{opt.label}</span>
                  <span className={`text-[10px] ${active ? "text-indigo-100" : "text-slate-500"}`}>
                    {opt.hint}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Recording stage */}
      <div className="relative mb-4 overflow-hidden rounded-2xl border border-white/10 bg-gradient-to-b from-slate-900/80 to-slate-950/90 px-4 pt-5 pb-3">
        <div
          className={`pointer-events-none absolute inset-0 transition-opacity duration-700 ${
            isRecording ? "opacity-100" : "opacity-0"
          }`}
          style={{
            background:
              "radial-gradient(18rem 10rem at 50% 30%, rgb(244 63 94 / 0.14), transparent 70%)",
          }}
        />

        <div className="relative flex flex-col items-center">
          <div className="relative flex h-24 w-24 items-center justify-center">
            {isRecording && (
              <>
                <span className="animate-ring absolute inset-0 rounded-full bg-rose-500/40" />
                <span
                  className="animate-ring absolute inset-0 rounded-full bg-rose-500/30"
                  style={{ animationDelay: "0.6s" }}
                />
              </>
            )}
            <button
              type="button"
              onClick={() => void handleToggleRecording()}
              disabled={isConnecting || isFinalizing}
              aria-label={buttonLabel}
              className={`relative flex h-20 w-20 items-center justify-center rounded-full text-white shadow-2xl transition duration-300 hover:scale-105 active:scale-95 disabled:cursor-not-allowed disabled:opacity-70 disabled:hover:scale-100 ${
                isRecording
                  ? "bg-gradient-to-br from-rose-500 to-pink-600 shadow-rose-600/40"
                  : "bg-gradient-to-br from-indigo-500 via-violet-500 to-fuchsia-500 shadow-indigo-600/40"
              }`}
            >
              {isConnecting || isFinalizing ? (
                <Loader2 className="h-8 w-8 animate-spin" />
              ) : isRecording ? (
                <Square className="h-7 w-7 fill-current" />
              ) : (
                <Mic className="h-8 w-8" />
              )}
            </button>
          </div>

          <p className="mt-2 text-sm font-semibold text-white">{buttonLabel}</p>
          <p className="font-mono text-2xl font-semibold tracking-wider text-slate-100 tabular-nums">
            {formatDuration(realtime.durationSeconds)}
          </p>

          {/* Live waveform */}
          <div
            className="mt-2 flex h-10 w-full items-center justify-center gap-[3px]"
            aria-label="Microphone level"
            role="meter"
            aria-valuemin={0}
            aria-valuemax={1}
            aria-valuenow={Number(realtime.rmsLevel.toFixed(2))}
          >
            {levels.map((level, idx) => (
              <span
                key={idx}
                className={`w-1 rounded-full transition-[height] duration-100 ease-out ${
                  isRecording
                    ? "bg-gradient-to-t from-rose-500 via-fuchsia-400 to-indigo-300"
                    : "bg-slate-700/70"
                }`}
                style={{ height: `${Math.round(level * 100)}%` }}
              />
            ))}
          </div>
        </div>

        <div className="relative mt-3 flex items-center justify-center border-t border-white/5 pt-3">
          <label className="inline-flex cursor-pointer items-center gap-2.5 text-xs text-slate-300 select-none">
            <input
              type="checkbox"
              checked={autoSave}
              disabled={isBusy}
              onChange={(e) => setAutoSave(e.target.checked)}
              className="peer sr-only"
            />
            <span className="relative h-5 w-9 rounded-full bg-slate-700 transition peer-checked:bg-emerald-500/80 peer-focus-visible:ring-2 peer-focus-visible:ring-indigo-400 peer-disabled:opacity-50 after:absolute after:top-0.5 after:left-0.5 after:h-4 after:w-4 after:rounded-full after:bg-white after:shadow after:transition peer-checked:after:translate-x-4" />
            Auto-save on stop
          </label>
        </div>
      </div>

      {realtime.errorMessage && (
        <div
          role="alert"
          className="animate-fade-up mb-4 rounded-xl border border-rose-500/40 bg-rose-950/60 px-3.5 py-2.5 text-xs text-rose-200"
        >
          {realtime.errorMessage}
        </div>
      )}

      {/* Stat tiles */}
      <div className="mb-4 grid grid-cols-3 gap-2">
        <div className="rounded-xl border border-white/5 bg-white/[0.03] px-3 py-2">
          <p className="flex items-center gap-1 text-[10px] font-semibold tracking-wider text-slate-500 uppercase">
            <Layers className="h-3 w-3" /> Segments
          </p>
          <p className="mt-0.5 text-sm font-semibold text-white tabular-nums">
            {realtime.segments.length}
          </p>
        </div>
        <div className="rounded-xl border border-white/5 bg-white/[0.03] px-3 py-2">
          <p className="flex items-center gap-1 text-[10px] font-semibold tracking-wider text-slate-500 uppercase">
            <Type className="h-3 w-3" /> Words
          </p>
          <p className="mt-0.5 text-sm font-semibold text-white tabular-nums">
            {wordCount} {wordCount === 1 ? "word" : "words"}
          </p>
        </div>
        <div className="rounded-xl border border-white/5 bg-white/[0.03] px-3 py-2">
          <p className="flex items-center gap-1 text-[10px] font-semibold tracking-wider text-slate-500 uppercase">
            <Globe2 className="h-3 w-3" /> Language
          </p>
          <p className="mt-0.5 truncate text-sm font-semibold text-white">
            {realtime.primaryLanguage ? formatLanguageLabel(realtime.primaryLanguage) : "—"}
          </p>
        </div>
      </div>

      {/* Transcript */}
      <div className="flex flex-1 flex-col rounded-2xl border border-white/10 bg-slate-950/70">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/5 px-4 py-2.5">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
              Live Transcript
            </span>
            {realtime.detectedLanguages.map((lang) => (
              <span
                key={lang}
                className="rounded-md bg-indigo-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-200 ring-1 ring-indigo-500/30"
              >
                {lang.toUpperCase()}
              </span>
            ))}
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => void handleCopy()}
              disabled={!realtime.fullText}
              className="inline-flex items-center gap-1 rounded-lg border border-white/10 px-2 py-1 text-xs text-slate-300 transition hover:bg-white/5 disabled:opacity-40"
            >
              {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
              {copied ? "Copied" : "Copy"}
            </button>
            <button
              type="button"
              onClick={realtime.resetSession}
              disabled={isBusy || (!realtime.fullText && !realtime.errorMessage)}
              className="inline-flex items-center gap-1 rounded-lg border border-white/10 px-2 py-1 text-xs text-slate-300 transition hover:bg-white/5 disabled:opacity-40"
            >
              <RotateCcw className="h-3 w-3" />
              Clear
            </button>
          </div>
        </div>

        <div
          ref={transcriptRef}
          aria-live="polite"
          className="max-h-[320px] min-h-[180px] flex-1 overflow-y-auto scroll-smooth px-4 py-3 text-[15px] leading-relaxed text-slate-100"
        >
          {!hasTranscript ? (
            isRecording ? (
              <p className="shimmer-text font-medium">Listening… start speaking</p>
            ) : (
              <div className="flex h-full min-h-[150px] flex-col items-center justify-center text-center">
                <Mic className="mb-2 h-6 w-6 text-slate-600" />
                <p className="text-sm text-slate-500">
                  Click <span className="font-medium text-slate-300">Start Recording</span> and
                  speak in Hindi, English, or both.
                  <br />
                  Live words will stream here in real time.
                </p>
              </div>
            )
          ) : (
            <p className="whitespace-pre-wrap">
              <span>{realtime.committedText}</span>
              {realtime.committedText && realtime.interimText ? " " : ""}
              {realtime.interimText && (
                <span className="rounded bg-indigo-500/15 px-1 text-indigo-200">
                  {realtime.interimText}
                </span>
              )}
              {isRecording && (
                <span className="animate-caret ml-0.5 inline-block h-4 w-0.5 translate-y-0.5 bg-fuchsia-300" />
              )}
            </p>
          )}
        </div>

        {!isBusy && realtime.fullText.trim() && !realtime.lastSavedRecord && (
          <div className="flex justify-end border-t border-white/5 px-4 py-3">
            <button
              type="button"
              onClick={() => void handleSaveSnapshot()}
              disabled={savingManual}
              className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-emerald-500 to-teal-500 px-3.5 py-1.5 text-xs font-semibold text-white shadow-lg shadow-emerald-600/20 transition hover:brightness-110 disabled:opacity-60"
            >
              {savingManual ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Save className="h-3.5 w-3.5" />
              )}
              Save to History
            </button>
          </div>
        )}

        {realtime.lastSavedRecord && !isBusy && (
          <div className="flex items-center gap-1.5 border-t border-white/5 px-4 py-2.5 text-xs text-emerald-300">
            <Check className="h-3.5 w-3.5" />
            Saved to history as “{realtime.lastSavedRecord.title}”
          </div>
        )}
      </div>
    </section>
  );
}
