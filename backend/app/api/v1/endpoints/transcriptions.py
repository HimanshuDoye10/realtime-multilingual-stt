"""REST CRUD endpoints for managing persisted transcriptions."""

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.models.transcription import TranscriptionStatus
from app.repositories.transcription_repo import SortField, SortOrder, TranscriptionRepository
from app.schemas.common import ErrorResponse, PaginatedResponse
from app.schemas.transcription import (
    TranscriptionCreate,
    TranscriptionResponse,
    TranscriptionUpdate,
)
from app.services.transcription_service import TranscriptionService

router = APIRouter(prefix="/transcriptions", tags=["Transcriptions"])


def get_transcription_service(
    session: AsyncSession = Depends(get_db_session),
) -> TranscriptionService:
    """Build per-request TranscriptionService backed by the request DB session."""
    return TranscriptionService(TranscriptionRepository(session))


@router.post(
    "",
    response_model=TranscriptionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new transcription record",
    responses={
        422: {"model": ErrorResponse, "description": "Validation error"},
        503: {"model": ErrorResponse, "description": "Database error"},
    },
)
async def create_transcription(
    payload: TranscriptionCreate,
    service: TranscriptionService = Depends(get_transcription_service),
) -> TranscriptionResponse:
    """Create and persist a multilingual transcription entry."""
    return await service.create_transcription(payload)


@router.get(
    "",
    response_model=PaginatedResponse[TranscriptionResponse],
    summary="List and search transcription history",
)
async def list_transcriptions(
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=200),
    language: str | None = Query(default=None, max_length=16, pattern=r"^[a-zA-Z-]{2,16}$"),
    status_filter: TranscriptionStatus | None = Query(default=None, alias="status"),
    sort_by: SortField = Query(default="created_at"),
    sort_order: SortOrder = Query(default="desc"),
    service: TranscriptionService = Depends(get_transcription_service),
) -> PaginatedResponse[TranscriptionResponse]:
    """Return paginated transcription history with optional search and filtering."""
    return await service.list_transcriptions(
        page=page,
        page_size=page_size,
        search=search,
        language=language,
        status=status_filter.value if status_filter else None,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get(
    "/{transcription_id}",
    response_model=TranscriptionResponse,
    summary="Get a single transcription by ID",
    responses={
        404: {"model": ErrorResponse, "description": "Transcription not found"},
        422: {"model": ErrorResponse, "description": "Invalid UUID"},
    },
)
async def get_transcription(
    transcription_id: uuid.UUID,
    service: TranscriptionService = Depends(get_transcription_service),
) -> TranscriptionResponse:
    """Retrieve a single transcription record by UUID."""
    return await service.get_transcription(transcription_id)


@router.patch(
    "/{transcription_id}",
    response_model=TranscriptionResponse,
    summary="Update a transcription record",
    responses={
        404: {"model": ErrorResponse, "description": "Transcription not found"},
        422: {"model": ErrorResponse, "description": "Validation error"},
    },
)
async def update_transcription(
    transcription_id: uuid.UUID,
    payload: TranscriptionUpdate,
    service: TranscriptionService = Depends(get_transcription_service),
) -> TranscriptionResponse:
    """Apply partial edits (title, full_text, language, status, segments) to a record."""
    return await service.update_transcription(transcription_id, payload)


@router.delete(
    "/{transcription_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a transcription record",
    responses={
        404: {"model": ErrorResponse, "description": "Transcription not found"},
        422: {"model": ErrorResponse, "description": "Invalid UUID"},
    },
)
async def delete_transcription(
    transcription_id: uuid.UUID,
    service: TranscriptionService = Depends(get_transcription_service),
) -> Response:
    """Delete a transcription record permanently."""
    await service.delete_transcription(transcription_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
