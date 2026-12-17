import { useState } from "react";
import { Loader2, Plus, X } from "lucide-react";

import type { TranscriptionCreatePayload } from "../types/transcription";

interface CreateTranscriptModalProps {
  onClose: () => void;
  onCreate: (payload: TranscriptionCreatePayload) => Promise<void>;
}

export function CreateTranscriptModal({ onClose, onCreate }: CreateTranscriptModalProps) {
  const [title, setTitle] = useState("");
  const [fullText, setFullText] = useState("");
  const [primaryLanguage, setPrimaryLanguage] = useState("mixed");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!fullText.trim()) {
      setError("Transcription text cannot be empty.");
      return;
    }

    setSaving(true);
    try {
      const detected =
        primaryLanguage === "mixed"
          ? ["hi", "en"]
          : primaryLanguage
            ? [primaryLanguage]
            : [];

      await onCreate({
        title: title.trim() || undefined,
        full_text: fullText.trim(),
        primary_language: primaryLanguage || null,
        detected_languages: detected,
        stt_provider: "manual",
        status: "completed",
      });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create transcription.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="create-modal-title"
      className="fixed inset-0 z-40 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-md animate-[fade-up_0.2s_ease-out_both]"
    >
      <div className="w-full max-w-lg animate-scale-in rounded-2xl border border-white/10 bg-slate-900/95 shadow-2xl shadow-black/60 ring-1 ring-white/5">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
          <h2 id="create-modal-title" className="text-base font-semibold text-white">
            Create Manual Transcription
          </h2>
          <button
            type="button"
            aria-label="Close create dialog"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4 p-5">
          {error && (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/40 bg-rose-950/60 px-3 py-2 text-xs text-rose-200"
            >
              {error}
            </div>
          )}

          <div>
            <label htmlFor="create-title" className="mb-1 block text-xs font-medium text-slate-300">
              Title (optional)
            </label>
            <input
              id="create-title"
              type="text"
              maxLength={255}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Auto-generated from text if left blank"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="create-language"
              className="mb-1 block text-xs font-medium text-slate-300"
            >
              Language
            </label>
            <select
              id="create-language"
              value={primaryLanguage}
              onChange={(e) => setPrimaryLanguage(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            >
              <option value="mixed">Hindi + English (mixed)</option>
              <option value="hi">Hindi (hi)</option>
              <option value="en">English (en)</option>
            </select>
          </div>

          <div>
            <label htmlFor="create-text" className="mb-1 block text-xs font-medium text-slate-300">
              Transcript Text
            </label>
            <textarea
              id="create-text"
              rows={5}
              value={fullText}
              onChange={(e) => setFullText(e.target.value)}
              placeholder="नमस्ते team, today we are verifying CRUD persistence..."
              className="w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
            >
              {saving ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Plus className="h-3.5 w-3.5" />
              )}
              Create Entry
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
