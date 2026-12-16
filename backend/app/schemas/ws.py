"""Pydantic schemas for real-time WebSocket transcription control and event messages."""

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.transcription import LANGUAGE_CODE_PATTERN, TranscriptionResponse


class WSStartMessage(BaseModel):
    """Client handshake payload configuring a live transcription session."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    type: Literal["start"]
    title: str | None = Field(default=None, max_length=255)
    language: str | None = Field(default=None, max_length=16)
    audio_format: Literal["pcm_s16le", "encoded"] = "pcm_s16le"
    sample_rate: int = Field(default=16000, ge=8000, le=48000)
    auto_save: bool = True

    @field_validator("language")
    @classmethod
    def validate_language(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not cleaned or cleaned in ("auto", "mixed"):
            return None
        if not LANGUAGE_CODE_PATTERN.match(cleaned):
            raise ValueError(
                f"Invalid language code '{value}'. Expected ISO code like 'en', 'hi', or 'auto'."
            )
        return cleaned

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is not None and not value:
            return None
        return value


class WSStopMessage(BaseModel):
    """Client command requesting finalization and optional persistence."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["stop"]
    save: bool | None = None


class WSPingMessage(BaseModel):
    """Client heartbeat ping command."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["ping"]


class WSSessionStartedEvent(BaseModel):
    """Server event sent immediately after session creation or configuration."""

    type: Literal["session_started"] = "session_started"
    session_id: str
    provider: str
    sample_rate: int
    audio_format: str
    language: str


class WSPartialTranscriptEvent(BaseModel):
    """Server event carrying live incremental transcription state."""

    type: Literal["partial"] = "partial"
    session_id: str
    committed_text: str
    interim_text: str
    full_text: str
    primary_language: str | None
    detected_languages: list[str]
    segments: list[dict[str, Any]]
    duration_seconds: float
    rms: float


class WSFinalTranscriptEvent(BaseModel):
    """Server event emitted when a streaming session finishes."""

    type: Literal["final"] = "final"
    session_id: str
    full_text: str
    primary_language: str | None
    detected_languages: list[str]
    segments: list[dict[str, Any]]
    duration_seconds: float


class WSSavedEvent(BaseModel):
    """Server event confirming database persistence of a finished session."""

    type: Literal["saved"] = "saved"
    session_id: str
    transcription: TranscriptionResponse


class WSErrorEvent(BaseModel):
    """Server error frame with standardized error code and recoverability."""

    type: Literal["error"] = "error"
    session_id: str
    code: str
    message: str
    recoverable: bool = True


class WSPongEvent(BaseModel):
    """Server heartbeat response."""

    type: Literal["pong"] = "pong"
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
