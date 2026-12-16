"""Repository layer encapsulating transcription database queries."""

import logging
import uuid
from typing import Any, Literal

from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DatabaseOperationError
from app.models.transcription import Transcription

logger = logging.getLogger(__name__)

SortField = Literal["created_at", "updated_at", "duration_seconds", "title"]
SortOrder = Literal["asc", "desc"]

_SORT_COLUMN_MAP = {
    "created_at": Transcription.created_at,
    "updated_at": Transcription.updated_at,
    "duration_seconds": Transcription.duration_seconds,
    "title": Transcription.title,
}


def _escape_like_pattern(term: str) -> str:
    """Escape SQL LIKE wildcard characters so user search input is treated literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class TranscriptionRepository:
    """Async data-access operations for Transcription entities."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, transcription: Transcription) -> Transcription:
        """Persist a new transcription record and return the refreshed entity."""
        try:
            self.session.add(transcription)
            await self.session.commit()
            await self.session.refresh(transcription)
            return transcription
        except SQLAlchemyError as exc:
            await self.session.rollback()
            logger.exception("Failed to create transcription record: %s", exc)
            raise DatabaseOperationError("Failed to create transcription record.") from exc

    async def get_by_id(self, transcription_id: uuid.UUID) -> Transcription | None:
        """Fetch a single transcription by UUID, returning None if missing."""
        try:
            stmt = select(Transcription).where(Transcription.id == transcription_id)
            result = await self.session.execute(stmt)
            return result.scalar_one_or_none()
        except SQLAlchemyError as exc:
            logger.exception("Failed to fetch transcription %s: %s", transcription_id, exc)
            raise DatabaseOperationError("Failed to fetch transcription record.") from exc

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
    ) -> tuple[list[Transcription], int]:
        """Return paginated transcriptions and total count matching optional filters."""
        try:
            filters: list[Any] = []
            if search and search.strip():
                escaped = _escape_like_pattern(search.strip())
                pattern = f"%{escaped}%"
                filters.append(
                    or_(
                        Transcription.title.ilike(pattern, escape="\\"),
                        Transcription.full_text.ilike(pattern, escape="\\"),
                    )
                )

            if language and language.strip():
                filters.append(Transcription.primary_language == language.strip().lower())

            if status and status.strip():
                filters.append(Transcription.status == status.strip().lower())

            count_stmt = select(func.count()).select_from(Transcription)
            if filters:
                count_stmt = count_stmt.where(*filters)
            total = int((await self.session.execute(count_stmt)).scalar_one())

            sort_col = _SORT_COLUMN_MAP.get(sort_by, Transcription.created_at)
            order_expr = asc(sort_col) if sort_order == "asc" else desc(sort_col)

            stmt = select(Transcription)
            if filters:
                stmt = stmt.where(*filters)
            stmt = (
                stmt.order_by(order_expr, desc(Transcription.id))
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
            rows = list((await self.session.execute(stmt)).scalars().all())
            return rows, total
        except SQLAlchemyError as exc:
            logger.exception("Failed to list transcriptions: %s", exc)
            raise DatabaseOperationError("Failed to query transcription history.") from exc

    async def update(
        self,
        transcription: Transcription,
        updates: dict[str, Any],
    ) -> Transcription:
        """Apply partial updates to an existing transcription record."""
        try:
            for key, value in updates.items():
                setattr(transcription, key, value)
            await self.session.commit()
            await self.session.refresh(transcription)
            return transcription
        except SQLAlchemyError as exc:
            await self.session.rollback()
            logger.exception("Failed to update transcription %s: %s", transcription.id, exc)
            raise DatabaseOperationError("Failed to update transcription record.") from exc

    async def delete(self, transcription: Transcription) -> None:
        """Delete a transcription record from the database."""
        try:
            await self.session.delete(transcription)
            await self.session.commit()
        except SQLAlchemyError as exc:
            await self.session.rollback()
            logger.exception("Failed to delete transcription %s: %s", transcription.id, exc)
            raise DatabaseOperationError("Failed to delete transcription record.") from exc
