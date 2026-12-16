import type {
  ApiErrorDetailItem,
  ApiErrorEnvelope,
  ListTranscriptionsParams,
  PaginatedResponse,
  ReadinessResponse,
  TranscriptionCreatePayload,
  TranscriptionRecord,
  TranscriptionUpdatePayload,
} from "../types/transcription";

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined;
  if (configured && configured.trim().length > 0) {
    return configured.trim().replace(/\/+$/, "");
  }
  return "/api/v1";
}

export function getWsBaseUrl(): string {
  const configured = import.meta.env.VITE_WS_BASE_URL as string | undefined;
  if (configured && configured.trim().length > 0) {
    return configured.trim().replace(/\/+$/, "");
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/api/v1`;
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: ApiErrorDetailItem[];
  readonly requestId?: string;

  constructor(
    message: string,
    status: number,
    code = "API_ERROR",
    details: ApiErrorDetailItem[] = [],
    requestId?: string
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

async function parseErrorResponse(response: Response): Promise<ApiClientError> {
  try {
    const body = (await response.json()) as Partial<ApiErrorEnvelope>;
    if (body && body.error) {
      return new ApiClientError(
        body.error.message || `Request failed with status ${response.status}`,
        response.status,
        body.error.code || `HTTP_${response.status}`,
        body.error.details || [],
        body.error.request_id
      );
    }
  } catch {
    // Response body is not JSON
  }
  return new ApiClientError(
    response.statusText || `Request failed with status ${response.status}`,
    response.status,
    `HTTP_${response.status}`
  );
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl()}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers || {}),
      },
    });
  } catch (err) {
    const detail = err instanceof Error ? err.message : "Network connection failed";
    throw new ApiClientError(`Unable to reach server: ${detail}`, 0, "NETWORK_ERROR");
  }

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const apiClient = {
  checkReadiness(): Promise<ReadinessResponse> {
    return requestJson<ReadinessResponse>("/ready");
  },

  listTranscriptions(
    params: ListTranscriptionsParams = {}
  ): Promise<PaginatedResponse<TranscriptionRecord>> {
    const searchParams = new URLSearchParams();
    if (params.page) searchParams.set("page", String(params.page));
    if (params.page_size) searchParams.set("page_size", String(params.page_size));
    if (params.search && params.search.trim()) {
      searchParams.set("search", params.search.trim());
    }
    if (params.language && params.language.trim()) {
      searchParams.set("language", params.language.trim());
    }
    if (params.status) searchParams.set("status", params.status);
    if (params.sort_by) searchParams.set("sort_by", params.sort_by);
    if (params.sort_order) searchParams.set("sort_order", params.sort_order);

    const qs = searchParams.toString();
    return requestJson<PaginatedResponse<TranscriptionRecord>>(
      `/transcriptions${qs ? `?${qs}` : ""}`
    );
  },

  getTranscription(id: string): Promise<TranscriptionRecord> {
    return requestJson<TranscriptionRecord>(`/transcriptions/${encodeURIComponent(id)}`);
  },

  createTranscription(payload: TranscriptionCreatePayload): Promise<TranscriptionRecord> {
    return requestJson<TranscriptionRecord>("/transcriptions", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  updateTranscription(
    id: string,
    payload: TranscriptionUpdatePayload
  ): Promise<TranscriptionRecord> {
    return requestJson<TranscriptionRecord>(`/transcriptions/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  deleteTranscription(id: string): Promise<void> {
    return requestJson<void>(`/transcriptions/${encodeURIComponent(id)}`, {
      method: "DELETE",
    });
  },
};
