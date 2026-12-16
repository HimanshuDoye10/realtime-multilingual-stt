import { afterEach, describe, expect, it, vi } from "vitest";

import { apiClient, ApiClientError } from "../api/client";
import {
  computeAudioRms,
  downsampleFloat32ToPcm16,
  formatDuration,
  formatLanguageLabel,
} from "../utils/format";

describe("format utilities", () => {
  it("formats durations and language labels cleanly", () => {
    expect(formatDuration(0)).toBe("00:00");
    expect(formatDuration(125.9)).toBe("02:05");
    expect(formatDuration(-5)).toBe("00:00");

    expect(formatLanguageLabel("hi")).toBe("Hindi");
    expect(formatLanguageLabel("en")).toBe("English");
    expect(formatLanguageLabel("mixed")).toBe("Hindi + English (Mixed)");
  });

  it("downsamples 48kHz float32 audio to 16kHz PCM16 bytes", () => {
    const input = new Float32Array(4800).fill(0.5);
    const buffer = downsampleFloat32ToPcm16(input, 48000, 16000);
    expect(buffer.byteLength).toBe(1600 * 2);

    const view = new DataView(buffer);
    expect(view.getInt16(0, true)).toBeGreaterThan(15000);
    expect(computeAudioRms(input)).toBeCloseTo(0.5, 4);
  });
});

describe("apiClient error normalization", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("extracts backend ApiErrorEnvelope into ApiClientError", async () => {
    const mockResponse = new Response(
      JSON.stringify({
        error: {
          code: "RESOURCE_NOT_FOUND",
          message: "Transcription with id '123' was not found.",
          details: [],
          request_id: "req-xyz",
          timestamp: "2026-12-16T00:00:00Z",
        },
      }),
      { status: 404, headers: { "Content-Type": "application/json" } }
    );
    vi.spyOn(globalThis, "fetch").mockResolvedValue(mockResponse);

    await expect(apiClient.getTranscription("123")).rejects.toMatchObject({
      name: "ApiClientError",
      status: 404,
      code: "RESOURCE_NOT_FOUND",
      requestId: "req-xyz",
    } satisfies Partial<ApiClientError>);
  });
});
