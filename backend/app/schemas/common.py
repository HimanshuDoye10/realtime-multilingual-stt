"""Shared API response, error, health, and pagination schemas."""

from datetime import UTC, datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ErrorItem(BaseModel):
    """Single validation or diagnostic error item."""

    field: str | None = None
    message: str
    type: str | None = None


class ErrorPayload(BaseModel):
    """Standardized API error payload."""

    code: str
    message: str
    details: list[dict[str, Any]] = Field(default_factory=list)
    request_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ErrorResponse(BaseModel):
    """Top-level error response envelope."""

    error: ErrorPayload


class HealthResponse(BaseModel):
    """Liveness health check response."""

    status: Literal["ok"] = "ok"
    app: str
    version: str
    environment: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ComponentStatus(BaseModel):
    """Status report for an individual backend dependency."""

    status: Literal["up", "down", "not_configured"]
    detail: str | None = None


class ReadinessResponse(BaseModel):
    """Readiness probe reporting dependency states."""

    status: Literal["ready", "degraded"]
    app: str
    version: str
    stt_provider: str
    components: dict[str, ComponentStatus]
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PaginationMeta(BaseModel):
    """Pagination metadata returned with collection endpoints."""

    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total_pages: int = Field(ge=0)


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated response container."""

    items: list[T]
    pagination: PaginationMeta
