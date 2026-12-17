import {
  AudioLines,
  ChevronLeft,
  ChevronRight,
  Clock,
  Edit3,
  Eye,
  FileText,
  History,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";

import type {
  PaginationMeta,
  SortField,
  SortOrder,
  TranscriptionRecord,
  TranscriptionStatus,
} from "../types/transcription";
import { formatDuration, formatLanguageLabel, formatTimestamp } from "../utils/format";

interface HistoryDashboardProps {
  records: TranscriptionRecord[];
  pagination: PaginationMeta;
  loading: boolean;
  error: string | null;
  search: string;
  languageFilter: string;
  statusFilter: TranscriptionStatus | "";
  sortBy: SortField;
  sortOrder: SortOrder;
  onSearchChange: (val: string) => void;
  onLanguageFilterChange: (val: string) => void;
  onStatusFilterChange: (val: TranscriptionStatus | "") => void;
  onSortChange: (sortBy: SortField, sortOrder: SortOrder) => void;
  onPageChange: (page: number) => void;
  onRefresh: () => void;
  onSelectRecord: (record: TranscriptionRecord, mode: "view" | "edit") => void;
  onRequestDelete: (record: TranscriptionRecord) => void;
}

const STATUS_BADGE_MAP: Record<TranscriptionStatus, string> = {
  completed: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30",
  in_progress: "bg-amber-500/15 text-amber-300 ring-amber-500/30",
  failed: "bg-rose-500/15 text-rose-300 ring-rose-500/30",
};

const LANGUAGE_ACCENT: Record<string, string> = {
  mixed: "from-fuchsia-400 to-indigo-400",
  hi: "from-amber-400 to-orange-500",
  en: "from-sky-400 to-indigo-500",
};

const SELECT_CLASS =
  "rounded-xl border border-white/10 bg-slate-950/70 px-3 py-2 text-xs text-white transition focus:border-indigo-400/60 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none";

export function HistoryDashboard({
  records,
  pagination,
  loading,
  error,
  search,
  languageFilter,
  statusFilter,
  sortBy,
  sortOrder,
  onSearchChange,
  onLanguageFilterChange,
  onStatusFilterChange,
  onSortChange,
  onPageChange,
  onRefresh,
  onSelectRecord,
  onRequestDelete,
}: HistoryDashboardProps) {
  return (
    <section className="glass-panel animate-fade-up flex flex-1 flex-col rounded-3xl p-5 sm:p-6 [animation-delay:80ms]">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 text-base font-semibold text-white">
            <History className="h-4 w-4 text-indigo-300" />
            Transcription History
          </h2>
          <p className="mt-0.5 text-xs text-slate-400">
            {pagination.total} {pagination.total === 1 ? "record" : "records"} stored in database
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/5 px-3.5 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-white/10 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {/* Page summary */}
      {records.length > 0 && (
        <div className="mb-4 grid grid-cols-3 gap-2">
          {[
            { label: "Total records", value: String(pagination.total) },
            {
              label: "Audio on page",
              value: formatDuration(records.reduce((sum, r) => sum + r.duration_seconds, 0)),
            },
            {
              label: "Words on page",
              value: records.reduce((sum, r) => sum + r.word_count, 0).toLocaleString(),
            },
          ].map((stat) => (
            <div
              key={stat.label}
              className="rounded-xl border border-white/5 bg-gradient-to-br from-white/[0.05] to-transparent px-3 py-2"
            >
              <p className="text-[10px] font-semibold tracking-wider text-slate-500 uppercase">
                {stat.label}
              </p>
              <p className="mt-0.5 font-mono text-sm font-semibold text-white tabular-nums">
                {stat.value}
              </p>
            </div>
          ))}
        </div>
      )}

      {/* Filters & Search */}
      <div className="mb-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative sm:col-span-2 lg:col-span-1">
          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-500" />
          <input
            type="search"
            aria-label="Search transcriptions"
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search text or title..."
            className="w-full rounded-xl border border-white/10 bg-slate-950/70 py-2 pr-3 pl-9 text-xs text-white placeholder-slate-500 transition focus:border-indigo-400/60 focus:ring-4 focus:ring-indigo-500/10 focus:outline-none"
          />
        </div>

        <select
          aria-label="Filter by language"
          value={languageFilter}
          onChange={(e) => onLanguageFilterChange(e.target.value)}
          className={SELECT_CLASS}
        >
          <option value="">All Languages</option>
          <option value="mixed">Hindi + English (Mixed)</option>
          <option value="hi">Hindi (hi)</option>
          <option value="en">English (en)</option>
        </select>

        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => onStatusFilterChange(e.target.value as TranscriptionStatus | "")}
          className={SELECT_CLASS}
        >
          <option value="">All Statuses</option>
          <option value="completed">Completed</option>
          <option value="in_progress">In Progress</option>
          <option value="failed">Failed</option>
        </select>

        <select
          aria-label="Sort order"
          value={`${sortBy}:${sortOrder}`}
          onChange={(e) => {
            const [field, order] = e.target.value.split(":") as [SortField, SortOrder];
            onSortChange(field, order);
          }}
          className={SELECT_CLASS}
        >
          <option value="created_at:desc">Newest First</option>
          <option value="created_at:asc">Oldest First</option>
          <option value="duration_seconds:desc">Longest Duration</option>
          <option value="title:asc">Title (A–Z)</option>
        </select>
      </div>

      {error && (
        <div
          role="alert"
          className="animate-fade-up mb-4 flex items-center justify-between gap-2 rounded-xl border border-rose-500/40 bg-rose-950/60 px-3.5 py-2.5 text-xs text-rose-200"
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={onRefresh}
            className="rounded-lg bg-rose-500/20 px-2 py-1 font-medium hover:bg-rose-500/30"
          >
            Retry
          </button>
        </div>
      )}

      {/* Records List */}
      <div className="flex-1 space-y-2.5">
        {loading && records.length === 0 ? (
          <div className="space-y-2.5">
            {[1, 2, 3].map((idx) => (
              <div
                key={idx}
                className="h-[104px] animate-pulse rounded-2xl border border-white/5 bg-white/[0.03]"
              />
            ))}
          </div>
        ) : records.length === 0 ? (
          <div className="flex min-h-[280px] flex-col items-center justify-center rounded-2xl border border-dashed border-white/10 bg-white/[0.02] p-6 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-500/10 ring-1 ring-indigo-500/20">
              <FileText className="h-6 w-6 text-indigo-300" />
            </div>
            <p className="text-sm font-medium text-slate-200">No transcriptions found</p>
            <p className="mt-1 max-w-xs text-xs text-slate-500">
              Start a live recording or add a manual transcription entry.
            </p>
          </div>
        ) : (
          records.map((record, index) => (
            <article
              key={record.id}
              style={{ animationDelay: `${index * 40}ms` }}
              className="group animate-fade-up relative overflow-hidden rounded-2xl border border-white/5 bg-white/[0.03] p-4 pl-5 transition duration-200 hover:-translate-y-0.5 hover:border-indigo-400/25 hover:bg-white/[0.05] hover:shadow-lg hover:shadow-indigo-950/40"
            >
              <span
                aria-hidden="true"
                className={`absolute inset-y-0 left-0 w-1 bg-gradient-to-b ${
                  LANGUAGE_ACCENT[record.primary_language ?? ""] ?? "from-slate-500 to-slate-600"
                }`}
              />
              <div className="flex items-start justify-between gap-3">
                <button
                  type="button"
                  onClick={() => onSelectRecord(record, "view")}
                  className="min-w-0 flex-1 text-left"
                  tabIndex={-1}
                >
                  <h3 className="flex items-center gap-2 truncate text-sm font-semibold text-white">
                    <AudioLines className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                    <span className="truncate">{record.title}</span>
                  </h3>
                  <p className="mt-1 line-clamp-2 text-[13px] leading-relaxed text-slate-300">
                    {record.full_text}
                  </p>
                </button>

                <div className="flex shrink-0 items-center gap-0.5 rounded-xl border border-white/5 bg-slate-950/60 p-0.5 transition sm:opacity-60 sm:group-hover:opacity-100 sm:focus-within:opacity-100">
                  <button
                    type="button"
                    aria-label={`View ${record.title}`}
                    title="View"
                    onClick={() => onSelectRecord(record, "view")}
                    className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/10 hover:text-white"
                  >
                    <Eye className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Edit ${record.title}`}
                    title="Edit"
                    onClick={() => onSelectRecord(record, "edit")}
                    className="rounded-lg p-1.5 text-slate-400 transition hover:bg-indigo-500/15 hover:text-indigo-300"
                  >
                    <Edit3 className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${record.title}`}
                    title="Delete"
                    onClick={() => onRequestDelete(record)}
                    className="rounded-lg p-1.5 text-slate-400 transition hover:bg-rose-500/15 hover:text-rose-400"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>

              <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                <span
                  className={`rounded-full px-2 py-0.5 font-semibold capitalize ring-1 ${
                    STATUS_BADGE_MAP[record.status] ??
                    "bg-slate-800 text-slate-300 ring-slate-700"
                  }`}
                >
                  {record.status.replace("_", " ")}
                </span>
                {record.primary_language && (
                  <span className="rounded-full bg-indigo-500/10 px-2 py-0.5 font-medium text-indigo-200 ring-1 ring-indigo-500/20">
                    {formatLanguageLabel(record.primary_language)}
                  </span>
                )}
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3 w-3" />
                  {formatDuration(record.duration_seconds)}
                </span>
                <span>{record.word_count} words</span>
                <span className="hidden sm:inline">· {record.stt_provider}</span>
                <span className="ml-auto text-slate-500">{formatTimestamp(record.updated_at)}</span>
              </div>
            </article>
          ))
        )}
      </div>

      {/* Pagination */}
      {pagination.total_pages > 1 && (
        <div className="mt-4 flex items-center justify-between border-t border-white/5 pt-3 text-xs text-slate-400">
          <span>
            Page <span className="font-semibold text-slate-200">{pagination.page}</span> of{" "}
            {pagination.total_pages}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={pagination.page <= 1 || loading}
              onClick={() => onPageChange(pagination.page - 1)}
              className="inline-flex items-center gap-1 rounded-full border border-white/10 px-3 py-1 text-slate-200 transition hover:bg-white/5 disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Prev
            </button>
            <button
              type="button"
              disabled={pagination.page >= pagination.total_pages || loading}
              onClick={() => onPageChange(pagination.page + 1)}
              className="inline-flex items-center gap-1 rounded-full border border-white/10 px-3 py-1 text-slate-200 transition hover:bg-white/5 disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
