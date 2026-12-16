import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../App";
import { apiClient } from "../api/client";
import type { TranscriptionRecord } from "../types/transcription";

const SAMPLE_RECORD: TranscriptionRecord = {
  id: "11111111-1111-1111-1111-111111111111",
  title: "Hinglish Standup Demo",
  full_text: "नमस्ते team, today we deployed fastAPI.",
  primary_language: "mixed",
  detected_languages: ["hi", "en"],
  segments: [
    {
      start: 0,
      end: 2.5,
      text: "नमस्ते team, today we deployed fastAPI.",
      language: "mixed",
      confidence: 0.94,
    },
  ],
  duration_seconds: 2.5,
  word_count: 6,
  stt_provider: "faster_whisper",
  status: "completed",
  created_at: "2026-12-16T10:00:00Z",
  updated_at: "2026-12-16T10:00:00Z",
};

describe("App Dashboard CRUD workflows", () => {
  beforeEach(() => {
    vi.spyOn(apiClient, "checkReadiness").mockResolvedValue({
      status: "ready",
      app: "Real-Time Multilingual STT",
      version: "0.1.0",
      stt_provider: "faster_whisper",
      components: {
        configuration: { status: "up", detail: "env=test" },
        database: { status: "up", detail: "Connected" },
        stt_engine: { status: "up", detail: "model=small configured" },
      },
      timestamp: "2026-12-16T10:00:00Z",
    });

    vi.spyOn(apiClient, "listTranscriptions").mockResolvedValue({
      items: [SAMPLE_RECORD],
      pagination: { total: 1, page: 1, page_size: 10, total_pages: 1 },
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders status bar, live studio, and persisted Hindi+English history", async () => {
    render(<App />);

    expect(await screen.findByText("Hinglish Standup Demo")).toBeInTheDocument();
    expect(screen.getByText(/faster_whisper · ready/i)).toBeInTheDocument();
    expect(screen.getByText(/नमस्ते team, today we deployed fastAPI\./)).toBeInTheDocument();
  });

  it("validates and updates an existing transcription via edit modal", async () => {
    const updatedRecord: TranscriptionRecord = {
      ...SAMPLE_RECORD,
      title: "Updated Standup Notes",
    };
    const updateSpy = vi
      .spyOn(apiClient, "updateTranscription")
      .mockResolvedValue(updatedRecord);

    render(<App />);
    await screen.findByText("Hinglish Standup Demo");

    fireEvent.click(screen.getByRole("button", { name: "Edit Hinglish Standup Demo" }));
    const titleInput = screen.getByLabelText("Title");
    fireEvent.change(titleInput, { target: { value: "Updated Standup Notes" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(SAMPLE_RECORD.id, {
        title: "Updated Standup Notes",
      });
    });
  });

  it("deletes a transcription after confirmation dialog", async () => {
    const deleteSpy = vi
      .spyOn(apiClient, "deleteTranscription")
      .mockResolvedValue(undefined);

    render(<App />);
    await screen.findByText("Hinglish Standup Demo");

    fireEvent.click(screen.getByRole("button", { name: "Delete Hinglish Standup Demo" }));
    expect(screen.getByText("Delete Transcription?")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Delete Permanently" }));
    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith(SAMPLE_RECORD.id);
    });
  });
});
