import { useState } from "react";
import {
  Check,
  Copy,
  Loader2,
  Mic,
  RotateCcw,
  Save,
  Square,
  Volume2,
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
  { value: "auto", label: "Auto Multilingual (Hindi + English)" },
  { value: "hi", label: "Hindi (हिन्दी)" },
  { value: "en", label: "English" },
];

export function LiveRecorderPanel({ realtime, onManualSave }: LiveRecorderPanelProps) {
  const [title, setTitle] = useState("");
  const [languageMode, setLanguageMode] = useState("auto");
  const [autoSave, setAutoSave] = useState(true);
  const [copied, setCopied] = useState(false);
  const [savingManual, setSavingManual] = useState(false);

  const isRecording = realtime.connectionState === "recording";
  const isConnecting = realtime.connectionState === "connecting";
  const isFinalizing = realtime.connectionState === "finalizing";
  const isBusy = isRecording || isConnecting || isFinalizing;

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

  const meterBars = Array.from({ length: 12 }, (_, idx) => {
    const threshold = (idx + 1) / 12;
    const active = isRecording && realtime.rmsLevel >= threshold * 0.65;
    return active;
  });

  return (
    <section className="flex flex-col rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-xl">
      <div className="mb-4 flex items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-white">Live Speech Studio</h2>
          <p className="text-xs text-slate-400">
            Speak naturally in Hindi, English, or mixed Hinglish
          </p>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
            isRecording
              ? "bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/30"
              : isConnecting || isFinalizing
                ? "bg-amber-500/15 text-amber-300 ring-1 ring-amber-500/30"
                : realtime.connectionState === "error"
                  ? "bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/30"
                  : "bg-slate-800 text-slate-300"
          }`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              isRecording ? "animate-pulse bg-rose-400" : "bg-current"
            }`}
          />
          {realtime.connectionState.toUpperCase()}
        </span>
      </div>

      {/* Controls */}
      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <div>
          <label
            htmlFor="session-title"
            className="mb-1 block text-xs font-medium text-slate-300"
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
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none disabled:opacity-60"
          />
        </div>

        <div>
          <label
            htmlFor="language-mode"
            className="mb-1 block text-xs font-medium text-slate-300"
          >
            Language Mode
          </label>
          <select
            id="language-mode"
            disabled={isBusy}
            value={languageMode}
            onChange={(e) => setLanguageMode(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none disabled:opacity-60"
          >
            {LANGUAGE_MODES.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950/70 p-3">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => void handleToggleRecording()}
            disabled={isConnecting || isFinalizing}
            className={`inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold text-white shadow-lg transition disabled:cursor-not-allowed disabled:opacity-60 ${
              isRecording
                ? "bg-rose-600 hover:bg-rose-500"
                : "bg-indigo-600 hover:bg-indigo-500"
            }`}
          >
            {isConnecting || isFinalizing ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : isRecording ? (
              <Square className="h-4 w-4 fill-current" />
            ) : (
              <Mic className="h-4 w-4" />
            )}
            {isConnecting
              ? "Connecting..."
              : isFinalizing
                ? "Finalizing..."
                : isRecording
                  ? "Stop Recording"
                  : "Start Recording"}
          </button>

          <div className="flex flex-col">
            <span className="font-mono text-sm font-semibold text-slate-100">
              {formatDuration(realtime.durationSeconds)}
            </span>
            <div className="mt-1 flex items-center gap-1" aria-label="Microphone level">
              <Volume2 className="mr-1 h-3 w-3 text-slate-500" />
              {meterBars.map((active, idx) => (
                <span
                  key={idx}
                  className={`h-2.5 w-1 rounded-full transition-colors ${
                    active ? "bg-emerald-400" : "bg-slate-800"
                  }`}
                />
              ))}
            </div>
          </div>
        </div>

        <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={autoSave}
            disabled={isBusy}
            onChange={(e) => setAutoSave(e.target.checked)}
            className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-indigo-500 focus:ring-indigo-500"
          />
          Auto-save on stop
        </label>
      </div>

      {realtime.errorMessage && (
        <div
          role="alert"
          className="mb-4 rounded-xl border border-rose-500/40 bg-rose-950/60 px-3.5 py-2.5 text-xs text-rose-200"
        >
          {realtime.errorMessage}
        </div>
      )}

      {/* Transcript Live Area */}
      <div className="flex flex-1 flex-col rounded-xl border border-slate-800 bg-slate-950 p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 pb-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-slate-400">
              {wordCount} {wordCount === 1 ? "word" : "words"}
            </span>
            {realtime.primaryLanguage && (
              <span className="rounded-md bg-indigo-500/15 px-2 py-0.5 text-xs font-medium text-indigo-300 ring-1 ring-indigo-500/30">
                {formatLanguageLabel(realtime.primaryLanguage)}
              </span>
            )}
            {realtime.detectedLanguages.map((lang) => (
              <span
                key={lang}
                className="rounded-md bg-slate-800 px-2 py-0.5 text-xs text-slate-300"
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
              className="inline-flex items-center gap-1 rounded-md border border-slate-700 px-2 py-1 text-xs text-slate-300 transition hover:bg-slate-800 disabled:opacity-40"
            >
              {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
              {copied ? "Copied" : "Copy"}
            </button>
            <button
              type="button"
              onClick={realtime.resetSession}
              disabled={isBusy || (!realtime.fullText && !realtime.errorMessage)}
              className="inline-flex items-center gap-1 rounded-md border border-slate-700 px-2 py-1 text-xs text-slate-300 transition hover:bg-slate-800 disabled:opacity-40"
            >
              <RotateCcw className="h-3 w-3" />
              Clear
            </button>
          </div>
        </div>

        <div className="min-h-[200px] flex-1 overflow-y-auto text-sm leading-relaxed text-slate-100">
          {!realtime.committedText && !realtime.interimText ? (
            <p className="text-slate-500">
              Click <span className="font-medium text-slate-300">Start Recording</span> and speak
              in Hindi, English, or both. Live words will stream here in real time.
            </p>
          ) : (
            <p className="whitespace-pre-wrap">
              <span>{realtime.committedText}</span>
              {realtime.committedText && realtime.interimText ? " " : ""}
              {realtime.interimText && (
                <span className="rounded bg-indigo-500/15 px-1 text-indigo-200 italic">
                  {realtime.interimText}
                </span>
              )}
            </p>
          )}
        </div>

        {!isBusy && realtime.fullText.trim() && !realtime.lastSavedRecord && (
          <div className="mt-3 flex justify-end border-t border-slate-800/80 pt-3">
            <button
              type="button"
              onClick={() => void handleSaveSnapshot()}
              disabled={savingManual}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-emerald-500 disabled:opacity-60"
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
      </div>
    </section>
  );
}
