import { Activity, Languages, Plus, RefreshCw } from "lucide-react";

import type { ReadinessResponse } from "../types/transcription";

interface HeaderStatusBarProps {
  readiness: ReadinessResponse | null;
  readinessError: string | null;
  onRefreshStatus: () => void;
  onOpenNewModal: () => void;
}

export function HeaderStatusBar({
  readiness,
  readinessError,
  onRefreshStatus,
  onOpenNewModal,
}: HeaderStatusBarProps) {
  const isHealthy = readiness?.status === "ready" && !readinessError;

  return (
    <header className="border-b border-slate-800/80 bg-slate-900/70 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600/20 ring-1 ring-indigo-500/40">
            <Languages className="h-5 w-5 text-indigo-400" />
          </div>
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-white">
              Multilingual Live STT Studio
            </h1>
            <p className="text-xs text-slate-400">
              Real-time Hindi &amp; English speech transcription with persistent history
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 rounded-full border border-slate-700/80 bg-slate-950/70 px-3 py-1.5 text-xs">
            <span
              className={`h-2 w-2 rounded-full ${
                isHealthy ? "bg-emerald-400 shadow-[0_0_8px_#34d399]" : "bg-amber-400"
              }`}
            />
            <Activity className="h-3.5 w-3.5 text-slate-400" />
            <span className="font-medium text-slate-200">
              {readinessError
                ? "API Offline"
                : readiness
                  ? `${readiness.stt_provider} · ${readiness.status}`
                  : "Checking..."}
            </span>
            <button
              type="button"
              onClick={onRefreshStatus}
              title="Refresh service status"
              aria-label="Refresh service status"
              className="ml-1 rounded p-0.5 text-slate-400 transition hover:bg-slate-800 hover:text-white"
            >
              <RefreshCw className="h-3 w-3" />
            </button>
          </div>

          <button
            type="button"
            onClick={onOpenNewModal}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:border-indigo-500/50 hover:bg-slate-700"
          >
            <Plus className="h-3.5 w-3.5" />
            New Manual Entry
          </button>
        </div>
      </div>
    </header>
  );
}
