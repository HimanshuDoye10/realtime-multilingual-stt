"""Strict Pydantic v2 schemas for transcription creation, updates, and responses."""

import re
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.transcription import TranscriptionStatus

LANGUAGE_CODE_PATTERN = re.compile(r"^[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{2,8})?$")


def _normalize_language_code(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    if not cleaned:
        return None
    if cleaned != "mixed" and not LANGUAGE_CODE_PATTERN.match(cleaned):
        raise ValueError(
            f"Invalid language code '{value}'. Expected ISO code like 'en', 'hi', or 'mixed'."
        )
    return cleaned


class TranscriptionSegment(BaseModel):
    """Single timed speech segment inside a transcription."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    start: float = Field(ge=0.0, le=86400.0)
    end: float = Field(ge=0.0, le=86400.0)
    text: str = Field(min_length=1, max_length=10000)
    language: str | None = Field(default=None, max_length=16)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("language")
    @classmethod
    def validate_language(cls, value: str | None) -> str | None:
        return _normalize_language_code(value)

    @model_validator(mode="after")
    def validate_time_range(self) -> "TranscriptionSegment":
        if self.end < self.start:
            raise ValueError("Segment 'end' timestamp must be greater than or equal to 'start'.")
        return self


class TranscriptionCreate(BaseModel):
    """Payload to create and persist a transcription record."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str | None = Field(default=None, max_length=255)
    full_text: str = Field(..., max_length=200_000)
    primary_language: str | None = Field(default=None, max_length=16)
    detected_languages: list[str] = Field(default_factory=list, max_length=20)
    segments: list[TranscriptionSegment] = Field(default_factory=list, max_length=5000)
    duration_seconds: float = Field(default=0.0, ge=0.0, le=86400.0)
    stt_provider: str = Field(default="faster_whisper", min_length=1, max_length=50)
    status: TranscriptionStatus = TranscriptionStatus.COMPLETED

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        if value is not None and not value:
            raise ValueError("Title cannot be blank when provided.")
        return value

    @field_validator("primary_language")
    @classmethod
    def validate_primary_language(cls, value: str | None) -> str | None:
        return _normalize_language_code(value)

    @field_validator("detected_languages")
    @classmethod
    def validate_detected_languages(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in values:
            code = _normalize_language_code(raw)
            if code and code not in seen:
                seen.add(code)
                normalized.append(code)
        return normalized

    @model_validator(mode="after")
    def validate_text_for_status(self) -> "TranscriptionCreate":
        if self.status == TranscriptionStatus.COMPLETED and not self.full_text.strip():
            raise ValueError("full_text cannot be empty for a completed transcription.")
        return self


class TranscriptionUpdate(BaseModel):
    """Partial update payload for modifying a persisted transcription."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=255)
    full_text: str | None = Field(default=None, min_length=1, max_length=200_000)
    primary_language: str | None = Field(default=None, max_length=16)
    detected_languages: list[str] | None = Field(default=None, max_length=20)
    segments: list[TranscriptionSegment] | None = Field(default=None, max_length=5000)
    duration_seconds: float | None = Field(default=None, ge=0.0, le=86400.0)
    status: TranscriptionStatus | None = None

    @field_validator("primary_language")
    @classmethod
    def validate_primary_language(cls, value: str | None) -> str | None:
        return _normalize_language_code(value)

    @field_validator("detected_languages")
    @classmethod
    def validate_detected_languages(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in values:
            code = _normalize_language_code(raw)
            if code and code not in seen:
                seen.add(code)
                normalized.append(code)
        return normalized

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "TranscriptionUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one updatable field must be provided.")
        non_nullable_fields = (
            "title",
            "full_text",
            "detected_languages",
            "segments",
            "duration_seconds",
            "status",
        )
        for non_nullable in non_nullable_fields:
            if non_nullable in self.model_fields_set and getattr(self, non_nullable) is None:
                raise ValueError(f"Field '{non_nullable}' cannot be null.")
        return self


class TranscriptionResponse(BaseModel):
    """Public representation of a transcription record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    full_text: str
    primary_language: str | None
    detected_languages: list[str]
    segments: list[dict[str, Any]]
    duration_seconds: float
    word_count: int
    stt_provider: str
    status: str
    created_at: datetime
    updated_at: datetime
