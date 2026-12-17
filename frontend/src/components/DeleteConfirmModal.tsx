import { useState } from "react";
import { AlertTriangle, Loader2, Trash2 } from "lucide-react";

import type { TranscriptionRecord } from "../types/transcription";

interface DeleteConfirmModalProps {
  record: TranscriptionRecord;
  onCancel: () => void;
  onConfirm: (id: string) => Promise<void>;
}

export function DeleteConfirmModal({
  record,
  onCancel,
  onConfirm,
}: DeleteConfirmModalProps) {
  const [deleting, setDeleting] = useState(false);

  const handleDelete = async () => {
    setDeleting(true);
    try {
      await onConfirm(record.id);
      onCancel();
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="delete-modal-title"
      className="fixed inset-0 z-40 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-md animate-[fade-up_0.2s_ease-out_both]"
    >
      <div className="w-full max-w-md animate-scale-in rounded-2xl border border-rose-500/30 bg-slate-900/95 p-5 shadow-2xl shadow-black/60">
        <div className="mb-3 flex items-center gap-3 text-rose-400">
          <AlertTriangle className="h-5 w-5 shrink-0" />
          <h2 id="delete-modal-title" className="text-base font-semibold text-white">
            Delete Transcription?
          </h2>
        </div>

        <p className="mb-5 text-xs leading-relaxed text-slate-300">
          Are you sure you want to permanently delete{" "}
          <span className="font-semibold text-white">“{record.title}”</span>? This action
          cannot be undone.
        </p>

        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            disabled={deleting}
            className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-800"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => void handleDelete()}
            disabled={deleting}
            className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-rose-500 disabled:opacity-60"
          >
            {deleting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Trash2 className="h-3.5 w-3.5" />
            )}
            Delete Permanently
          </button>
        </div>
      </div>
    </div>
  );
}
