import { AudioLines, Cpu, Database, Plus, RefreshCw } from "lucide-react";

import type { ComponentStatus, ReadinessResponse } from "../types/transcription";

interface HeaderStatusBarProps {
  readiness: ReadinessResponse | null;
  readinessError: string | null;
  onRefreshStatus: () => void;
  onOpenNewModal: () => void;
}

function componentDot(component: ComponentStatus | undefined, offline: boolean): string {
  if (offline || !component) return "bg-slate-600";
  if (component.status === "up") return "bg-emerald-400";
  if (component.status === "down") return "bg-rose-400";
  return "bg-amber-400";
}

export function HeaderStatusBar({
  readiness,
  readinessError,
  onRefreshStatus,
  onOpenNewModal,
}: HeaderStatusBarProps) {
  const isHealthy = readiness?.status === "ready" && !readinessError;
  const offline = Boolean(readinessError);
  const database = readiness?.components?.database;
  const engine = readiness?.components?.stt_engine;

  return (
    <header className="sticky top-0 z-30 border-b border-white/5 bg-slate-950/60 backdrop-blur-xl">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
        <div className="flex items-center gap-3">
          <div className="relative flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 via-violet-500 to-fuchsia-500 shadow-lg shadow-indigo-500/30">
            <AudioLines className="h-5 w-5 text-white" />
            <span className="absolute -right-0.5 -bottom-0.5 h-3 w-3 rounded-full border-2 border-slate-950 bg-emerald-400" />
          </div>
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-white">
              Multilingual <span className="text-gradient">Live STT</span> Studio
            </h1>
            <p className="text-xs text-slate-400">
              Real-time Hindi &amp; English speech transcription with persistent history
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-3 rounded-full border border-white/10 bg-slate-900/70 py-1.5 pr-2 pl-3 text-xs shadow-inner">
            <span className="relative flex h-2 w-2">
              {isHealthy && (
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60" />
              )}
              <span
                className={`relative inline-flex h-2 w-2 rounded-full ${
                  isHealthy ? "bg-emerald-400" : offline ? "bg-rose-400" : "bg-amber-400"
                }`}
              />
            </span>
            <span className="font-medium text-slate-200">
              {readinessError
                ? "API Offline"
                : readiness
                  ? `${readiness.stt_provider} · ${readiness.status}`
                  : "Checking..."}
            </span>

            <span className="hidden h-4 w-px bg-white/10 sm:block" />
            <span
              className="hidden items-center gap-1.5 text-slate-400 sm:inline-flex"
              title={database?.detail ?? "Database"}
            >
              <Database className="h-3.5 w-3.5" />
              <span className={`h-1.5 w-1.5 rounded-full ${componentDot(database, offline)}`} />
            </span>
            <span
              className="hidden items-center gap-1.5 text-slate-400 sm:inline-flex"
              title={engine?.detail ?? "Speech engine"}
            >
              <Cpu className="h-3.5 w-3.5" />
              <span className={`h-1.5 w-1.5 rounded-full ${componentDot(engine, offline)}`} />
            </span>

            <button
              type="button"
              onClick={onRefreshStatus}
              title="Refresh service status"
              aria-label="Refresh service status"
              className="rounded-full p-1 text-slate-400 transition hover:bg-white/10 hover:text-white"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>

          <button
            type="button"
            onClick={onOpenNewModal}
            className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/5 px-3.5 py-1.5 text-xs font-medium text-slate-100 transition hover:border-indigo-400/40 hover:bg-indigo-500/15"
          >
            <Plus className="h-3.5 w-3.5" />
            New Manual Entry
          </button>
        </div>
      </div>
    </header>
  );
}
