import { useCallback, useEffect, useState } from "react";

import { apiClient, ApiClientError } from "./api/client";
import { CreateTranscriptModal } from "./components/CreateTranscriptModal";
import { DeleteConfirmModal } from "./components/DeleteConfirmModal";
import { HeaderStatusBar } from "./components/HeaderStatusBar";
import { HistoryDashboard } from "./components/HistoryDashboard";
import { LiveRecorderPanel } from "./components/LiveRecorderPanel";
import { ToastContainer, type ToastMessage } from "./components/ToastContainer";
import { ViewEditTranscriptModal } from "./components/ViewEditTranscriptModal";
import { useRealtimeTranscription } from "./hooks/useRealtimeTranscription";
import type {
  PaginationMeta,
  ReadinessResponse,
  SortField,
  SortOrder,
  TranscriptionCreatePayload,
  TranscriptionRecord,
  TranscriptionStatus,
  TranscriptionUpdatePayload,
} from "./types/transcription";

const DEFAULT_PAGINATION: PaginationMeta = {
  total: 0,
  page: 1,
  page_size: 10,
  total_pages: 0,
};

export function App() {
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const [readinessError, setReadinessError] = useState<string | null>(null);

  const [records, setRecords] = useState<TranscriptionRecord[]>([]);
  const [pagination, setPagination] = useState<PaginationMeta>(DEFAULT_PAGINATION);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [languageFilter, setLanguageFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState<TranscriptionStatus | "">("");
  const [sortBy, setSortBy] = useState<SortField>("created_at");
  const [sortOrder, setSortOrder] = useState<SortOrder>("desc");

  const [selectedModal, setSelectedModal] = useState<{
    record: TranscriptionRecord;
    mode: "view" | "edit";
  } | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<TranscriptionRecord | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [toasts, setToasts] = useState<ToastMessage[]>([]);

  const pushToast = useCallback((variant: "success" | "error", text: string) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev, { id, variant, text }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, 4500);
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const fetchReadiness = useCallback(async () => {
    try {
      const status = await apiClient.checkReadiness();
      setReadiness(status);
      setReadinessError(null);
    } catch (err) {
      setReadinessError(err instanceof Error ? err.message : "Backend unavailable");
    }
  }, []);

  const fetchHistory = useCallback(async () => {
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const response = await apiClient.listTranscriptions({
        page,
        page_size: 10,
        search: debouncedSearch,
        language: languageFilter,
        status: statusFilter,
        sort_by: sortBy,
        sort_order: sortOrder,
      });
      setRecords(response.items);
      setPagination(response.pagination);
    } catch (err) {
      const message =
        err instanceof ApiClientError
          ? err.message
          : "Failed to load transcription history.";
      setHistoryError(message);
    } finally {
      setHistoryLoading(false);
    }
  }, [page, debouncedSearch, languageFilter, statusFilter, sortBy, sortOrder]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search);
      setPage(1);
    }, 280);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    void fetchReadiness();
  }, [fetchReadiness]);

  useEffect(() => {
    void fetchHistory();
  }, [fetchHistory]);

  const realtime = useRealtimeTranscription({
    onSaved: (record) => {
      pushToast("success", `Saved live transcription "${record.title}"`);
      setPage(1);
      void fetchHistory();
    },
    onError: (msg) => {
      pushToast("error", msg);
    },
  });

  const handleCreate = async (payload: TranscriptionCreatePayload) => {
    try {
      const created = await apiClient.createTranscription(payload);
      pushToast("success", `Created "${created.title}"`);
      setPage(1);
      await fetchHistory();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to save transcription.";
      pushToast("error", msg);
      throw err;
    }
  };

  const handleUpdate = async (id: string, payload: TranscriptionUpdatePayload) => {
    try {
      const updated = await apiClient.updateTranscription(id, payload);
      pushToast("success", `Updated "${updated.title}"`);
      await fetchHistory();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to update transcription.";
      pushToast("error", msg);
      throw err;
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await apiClient.deleteTranscription(id);
      pushToast("success", "Transcription deleted.");
      if (records.length === 1 && page > 1) {
        setPage((p) => p - 1);
      } else {
        await fetchHistory();
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to delete transcription.";
      pushToast("error", msg);
      throw err;
    }
  };

  return (
    <div className="flex min-h-screen flex-col text-slate-100">
      <HeaderStatusBar
        readiness={readiness}
        readinessError={readinessError}
        onRefreshStatus={() => void fetchReadiness()}
        onOpenNewModal={() => setCreateOpen(true)}
      />

      <main className="mx-auto grid w-full max-w-7xl flex-1 gap-6 px-4 py-6 sm:px-6 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <LiveRecorderPanel
            realtime={realtime}
            onManualSave={async (payload) => {
              await handleCreate(payload);
            }}
          />
        </div>

        <div className="flex flex-col lg:col-span-7">
          <HistoryDashboard
            records={records}
            pagination={pagination}
            loading={historyLoading}
            error={historyError}
            search={search}
            languageFilter={languageFilter}
            statusFilter={statusFilter}
            sortBy={sortBy}
            sortOrder={sortOrder}
            onSearchChange={setSearch}
            onLanguageFilterChange={(val) => {
              setLanguageFilter(val);
              setPage(1);
            }}
            onStatusFilterChange={(val) => {
              setStatusFilter(val);
              setPage(1);
            }}
            onSortChange={(field, order) => {
              setSortBy(field);
              setSortOrder(order);
              setPage(1);
            }}
            onPageChange={setPage}
            onRefresh={() => void fetchHistory()}
            onSelectRecord={(record, mode) => setSelectedModal({ record, mode })}
            onRequestDelete={(record) => setDeleteTarget(record)}
          />
        </div>
      </main>

      <footer className="mx-auto w-full max-w-7xl px-4 pb-6 text-center text-[11px] text-slate-600 sm:px-6">
        Real-time streaming over WebSocket · FastAPI · PostgreSQL · React
      </footer>

      {selectedModal && (
        <ViewEditTranscriptModal
          record={selectedModal.record}
          initialMode={selectedModal.mode}
          onClose={() => setSelectedModal(null)}
          onSave={handleUpdate}
        />
      )}

      {createOpen && (
        <CreateTranscriptModal
          onClose={() => setCreateOpen(false)}
          onCreate={handleCreate}
        />
      )}

      {deleteTarget && (
        <DeleteConfirmModal
          record={deleteTarget}
          onCancel={() => setDeleteTarget(null)}
          onConfirm={handleDelete}
        />
      )}

      <ToastContainer toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}

export default App;
