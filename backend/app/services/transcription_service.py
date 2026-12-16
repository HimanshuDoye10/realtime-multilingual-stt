"""Business logic layer for creating, querying, updating, and deleting transcriptions."""

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from app.core.exceptions import ResourceNotFoundError
from app.models.transcription import Transcription
from app.repositories.transcription_repo import SortField, SortOrder, TranscriptionRepository
from app.schemas.common import PaginatedResponse, PaginationMeta
from app.schemas.transcription import (
    TranscriptionCreate,
    TranscriptionResponse,
    TranscriptionUpdate,
)


def compute_word_count(text: str) -> int:
    """Count whitespace-delimited words across Unicode scripts (e.g., Devanagari + Latin)."""
    cleaned = text.strip()
    if not cleaned:
        return 0
    return len(cleaned.split())


def derive_default_title(full_text: str) -> str:
    """Generate a concise human-readable title when none was provided."""
    words = full_text.strip().split()
    if words:
        snippet = " ".join(words[:6])
        if len(words) > 6:
            snippet = f"{snippet}..."
        return snippet[:255]
    timestamp_label = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    return f"Live Transcription ({timestamp_label})"


def infer_primary_language(
    explicit_primary: str | None,
    detected_languages: list[str],
) -> str | None:
    """Resolve primary language label, marking multi-language transcripts as 'mixed'."""
    if explicit_primary:
        return explicit_primary
    if len(detected_languages) > 1:
        return "mixed"
    if len(detected_languages) == 1:
        return detected_languages[0]
    return None


class TranscriptionService:
    """Coordinates domain transformations and repository persistence."""

    def __init__(self, repository: TranscriptionRepository) -> None:
        self.repository = repository

    async def create_transcription(self, payload: TranscriptionCreate) -> TranscriptionResponse:
        """Create and persist a new transcription record."""
        title = payload.title or derive_default_title(payload.full_text)
        primary_language = infer_primary_language(
            payload.primary_language,
            payload.detected_languages,
        )
        segments_data = [segment.model_dump() for segment in payload.segments]
        entity = Transcription(
            title=title,
            full_text=payload.full_text,
            primary_language=primary_language,
            detected_languages=payload.detected_languages,
            segments=segments_data,
            duration_seconds=round(payload.duration_seconds, 3),
            word_count=compute_word_count(payload.full_text),
            stt_provider=payload.stt_provider,
            status=payload.status.value,
        )
        created = await self.repository.create(entity)
        return TranscriptionResponse.model_validate(created)

    async def get_transcription(self, transcription_id: uuid.UUID) -> TranscriptionResponse:
        """Fetch one transcription or raise ResourceNotFoundError."""
        entity = await self.repository.get_by_id(transcription_id)
        if entity is None:
            raise ResourceNotFoundError("Transcription", transcription_id)
        return TranscriptionResponse.model_validate(entity)

    async def list_transcriptions(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        search: str | None = None,
        language: str | None = None,
        status: str | None = None,
        sort_by: SortField = "created_at",
        sort_order: SortOrder = "desc",
    ) -> PaginatedResponse[TranscriptionResponse]:
        """List paginated transcriptions with search, filtering, and sorting."""
        rows, total = await self.repository.list_transcriptions(
            page=page,
            page_size=page_size,
            search=search,
            language=language,
            status=status,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        items = [TranscriptionResponse.model_validate(row) for row in rows]
        return PaginatedResponse[TranscriptionResponse](
            items=items,
            pagination=PaginationMeta(
                total=total,
                page=page,
                page_size=page_size,
                total_pages=total_pages,
            ),
        )

    async def update_transcription(
        self,
        transcription_id: uuid.UUID,
        payload: TranscriptionUpdate,
    ) -> TranscriptionResponse:
        """Apply validated partial updates to an existing transcription."""
        entity = await self.repository.get_by_id(transcription_id)
        if entity is None:
            raise ResourceNotFoundError("Transcription", transcription_id)

        updates: dict[str, Any] = {}
        fields = payload.model_fields_set

        if "title" in fields and payload.title is not None:
            updates["title"] = payload.title

        if "full_text" in fields and payload.full_text is not None:
            updates["full_text"] = payload.full_text
            updates["word_count"] = compute_word_count(payload.full_text)

        if "detected_languages" in fields and payload.detected_languages is not None:
            updates["detected_languages"] = payload.detected_languages
            if "primary_language" not in fields:
                updates["primary_language"] = infer_primary_language(
                    None,
                    payload.detected_languages,
                )

        if "primary_language" in fields:
            updates["primary_language"] = payload.primary_language

        if "segments" in fields and payload.segments is not None:
            updates["segments"] = [segment.model_dump() for segment in payload.segments]

        if "duration_seconds" in fields and payload.duration_seconds is not None:
            updates["duration_seconds"] = round(payload.duration_seconds, 3)

        if "status" in fields and payload.status is not None:
            updates["status"] = payload.status.value

        updated = await self.repository.update(entity, updates)
        return TranscriptionResponse.model_validate(updated)

    async def delete_transcription(self, transcription_id: uuid.UUID) -> None:
        """Delete an existing transcription or raise ResourceNotFoundError."""
        entity = await self.repository.get_by_id(transcription_id)
        if entity is None:
            raise ResourceNotFoundError("Transcription", transcription_id)
        await self.repository.delete(entity)
