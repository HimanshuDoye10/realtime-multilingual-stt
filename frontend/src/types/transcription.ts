export type TranscriptionStatus = "in_progress" | "completed" | "failed";

export type SortField = "created_at" | "updated_at" | "duration_seconds" | "title";
export type SortOrder = "asc" | "desc";

export interface TranscriptionSegment {
  start: number;
  end: number;
  text: string;
  language: string | null;
  confidence: number | null;
}

export interface TranscriptionRecord {
  id: string;
  title: string;
  full_text: string;
  primary_language: string | null;
  detected_languages: string[];
  segments: TranscriptionSegment[];
  duration_seconds: number;
  word_count: number;
  stt_provider: string;
  status: TranscriptionStatus;
  created_at: string;
  updated_at: string;
}

export interface TranscriptionCreatePayload {
  title?: string;
  full_text: string;
  primary_language?: string | null;
  detected_languages?: string[];
  segments?: TranscriptionSegment[];
  duration_seconds?: number;
  stt_provider?: string;
  status?: TranscriptionStatus;
}

export interface TranscriptionUpdatePayload {
  title?: string;
  full_text?: string;
  primary_language?: string | null;
  detected_languages?: string[];
  segments?: TranscriptionSegment[];
  duration_seconds?: number;
  status?: TranscriptionStatus;
}

export interface PaginationMeta {
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface PaginatedResponse<T> {
  items: T[];
  pagination: PaginationMeta;
}

export interface ListTranscriptionsParams {
  page?: number;
  page_size?: number;
  search?: string;
  language?: string;
  status?: TranscriptionStatus | "";
  sort_by?: SortField;
  sort_order?: SortOrder;
}

export interface ApiErrorDetailItem {
  field?: string;
  message: string;
  type?: string;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    details: ApiErrorDetailItem[];
    request_id: string;
    timestamp: string;
  };
}

export interface ComponentStatus {
  status: "up" | "down" | "not_configured";
  detail: string | null;
}

export interface ReadinessResponse {
  status: "ready" | "degraded";
  app: string;
  version: string;
  stt_provider: string;
  components: Record<string, ComponentStatus>;
  timestamp: string;
}

export type WSConnectionState =
  | "idle"
  | "connecting"
  | "recording"
  | "finalizing"
  | "error";

export interface WSSessionStartedEvent {
  type: "session_started";
  session_id: string;
  provider: string;
  sample_rate: number;
  audio_format: string;
  language: string;
}

export interface WSPartialTranscriptEvent {
  type: "partial";
  session_id: string;
  committed_text: string;
  interim_text: string;
  full_text: string;
  primary_language: string | null;
  detected_languages: string[];
  segments: TranscriptionSegment[];
  duration_seconds: number;
  rms: number;
}

export interface WSFinalTranscriptEvent {
  type: "final";
  session_id: string;
  full_text: string;
  primary_language: string | null;
  detected_languages: string[];
  segments: TranscriptionSegment[];
  duration_seconds: number;
}

export interface WSSavedEvent {
  type: "saved";
  session_id: string;
  transcription: TranscriptionRecord;
}

export interface WSErrorEvent {
  type: "error";
  session_id: string;
  code: string;
  message: string;
  recoverable: boolean;
}

export interface WSPongEvent {
  type: "pong";
  timestamp: string;
}

export type WSServerEvent =
  | WSSessionStartedEvent
  | WSPartialTranscriptEvent
  | WSFinalTranscriptEvent
  | WSSavedEvent
  | WSErrorEvent
  | WSPongEvent;
