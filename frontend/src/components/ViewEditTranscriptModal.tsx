import { useState } from "react";
import { Check, Copy, Edit3, Loader2, Save, X } from "lucide-react";

import type {
  TranscriptionRecord,
  TranscriptionStatus,
  TranscriptionUpdatePayload,
} from "../types/transcription";
import { formatDuration, formatLanguageLabel, formatTimestamp } from "../utils/format";

interface ViewEditTranscriptModalProps {
  record: TranscriptionRecord;
  initialMode: "view" | "edit";
  onClose: () => void;
  onSave: (id: string, payload: TranscriptionUpdatePayload) => Promise<void>;
}

export function ViewEditTranscriptModal({
  record,
  initialMode,
  onClose,
  onSave,
}: ViewEditTranscriptModalProps) {
  const [mode, setMode] = useState<"view" | "edit">(initialMode);
  const [title, setTitle] = useState(record.title);
  const [fullText, setFullText] = useState(record.full_text);
  const [primaryLanguage, setPrimaryLanguage] = useState(record.primary_language || "");
  const [status, setStatus] = useState<TranscriptionStatus>(record.status);
  const [saving, setSaving] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(record.full_text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard failure
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setValidationError(null);

    const trimmedTitle = title.trim();
    const trimmedText = fullText.trim();
    if (!trimmedTitle) {
      setValidationError("Title cannot be empty.");
      return;
    }
    if (!trimmedText) {
      setValidationError("Transcription text cannot be empty.");
      return;
    }

    const payload: TranscriptionUpdatePayload = {};
    if (trimmedTitle !== record.title) payload.title = trimmedTitle;
    if (trimmedText !== record.full_text) payload.full_text = trimmedText;
    const normalizedLang = primaryLanguage.trim().toLowerCase() || null;
    if (normalizedLang !== (record.primary_language ?? null)) {
      payload.primary_language = normalizedLang;
    }
    if (status !== record.status) payload.status = status;

    if (Object.keys(payload).length === 0) {
      setMode("view");
      return;
    }

    setSaving(true);
    try {
      await onSave(record.id, payload);
      onClose();
    } catch (err) {
      setValidationError(err instanceof Error ? err.message : "Failed to update transcription.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="modal-title"
      className="fixed inset-0 z-40 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-md animate-[fade-up_0.2s_ease-out_both]"
    >
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden animate-scale-in rounded-2xl border border-white/10 bg-slate-900/95 shadow-2xl shadow-black/60 ring-1 ring-white/5">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
          <div>
            <h2 id="modal-title" className="text-base font-semibold text-white">
              {mode === "edit" ? "Edit Transcription" : record.title}
            </h2>
            <p className="mt-0.5 text-xs text-slate-400">
              {formatDuration(record.duration_seconds)} · {record.word_count} words · Updated{" "}
              {formatTimestamp(record.updated_at)}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {mode === "view" && (
              <>
                <button
                  type="button"
                  onClick={() => void handleCopy()}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
                >
                  {copied ? (
                    <Check className="h-3.5 w-3.5 text-emerald-400" />
                  ) : (
                    <Copy className="h-3.5 w-3.5" />
                  )}
                  {copied ? "Copied" : "Copy"}
                </button>
                <button
                  type="button"
                  onClick={() => setMode("edit")}
                  className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
                >
                  <Edit3 className="h-3.5 w-3.5" />
                  Edit
                </button>
              </>
            )}
            <button
              type="button"
              aria-label="Close modal"
              onClick={onClose}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-5">
          {mode === "view" ? (
            <div className="space-y-5">
              <div className="flex flex-wrap gap-2">
                <span className="rounded-md bg-slate-800 px-2.5 py-1 text-xs text-slate-200">
                  Status: {record.status}
                </span>
                <span className="rounded-md bg-indigo-500/15 px-2.5 py-1 text-xs text-indigo-300">
                  Language: {formatLanguageLabel(record.primary_language)}
                </span>
                <span className="rounded-md bg-slate-800 px-2.5 py-1 text-xs text-slate-300">
                  Provider: {record.stt_provider}
                </span>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-950 p-4 text-sm leading-relaxed whitespace-pre-wrap text-slate-100">
                {record.full_text}
              </div>

              {record.segments.length > 0 && (
                <div>
                  <h3 className="mb-2 text-xs font-semibold tracking-wider text-slate-400 uppercase">
                    Timed Multilingual Segments ({record.segments.length})
                  </h3>
                  <div className="space-y-2">
                    {record.segments.map((seg, index) => (
                      <div
                        key={index}
                        className="flex items-start gap-3 rounded-lg border border-slate-800/80 bg-slate-950/60 px-3 py-2 text-xs"
                      >
                        <span className="shrink-0 font-mono text-slate-400">
                          {seg.start.toFixed(1)}s–{seg.end.toFixed(1)}s
                        </span>
                        {seg.language && (
                          <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-300 uppercase">
                            {seg.language}
                          </span>
                        )}
                        <span className="flex-1 text-slate-200">{seg.text}</span>
                        {seg.confidence !== null && seg.confidence !== undefined && (
                          <span className="shrink-0 text-slate-500">
                            {Math.round(seg.confidence * 100)}%
                          </span>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <form id="edit-transcription-form" onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
              {validationError && (
                <div
                  role="alert"
                  className="rounded-lg border border-rose-500/40 bg-rose-950/60 px-3 py-2 text-xs text-rose-200"
                >
                  {validationError}
                </div>
              )}

              <div>
                <label htmlFor="edit-title" className="mb-1 block text-xs font-medium text-slate-300">
                  Title
                </label>
                <input
                  id="edit-title"
                  type="text"
                  maxLength={255}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
                />
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="edit-language"
                    className="mb-1 block text-xs font-medium text-slate-300"
                  >
                    Primary Language
                  </label>
                  <select
                    id="edit-language"
                    value={primaryLanguage}
                    onChange={(e) => setPrimaryLanguage(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
                  >
                    <option value="">Unspecified</option>
                    <option value="mixed">Hindi + English (mixed)</option>
                    <option value="hi">Hindi (hi)</option>
                    <option value="en">English (en)</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="edit-status"
                    className="mb-1 block text-xs font-medium text-slate-300"
                  >
                    Status
                  </label>
                  <select
                    id="edit-status"
                    value={status}
                    onChange={(e) => setStatus(e.target.value as TranscriptionStatus)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
                  >
                    <option value="completed">Completed</option>
                    <option value="in_progress">In Progress</option>
                    <option value="failed">Failed</option>
                  </select>
                </div>
              </div>

              <div>
                <label htmlFor="edit-text" className="mb-1 block text-xs font-medium text-slate-300">
                  Transcription Text
                </label>
                <textarea
                  id="edit-text"
                  rows={7}
                  value={fullText}
                  onChange={(e) => setFullText(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-sm leading-relaxed text-white focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </form>
          )}
        </div>

        {mode === "edit" && (
          <div className="flex justify-end gap-2 border-t border-slate-800 px-5 py-3">
            <button
              type="button"
              onClick={() => setMode("view")}
              disabled={saving}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              form="edit-transcription-form"
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
            >
              {saving ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Save className="h-3.5 w-3.5" />
              )}
              Save Changes
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
