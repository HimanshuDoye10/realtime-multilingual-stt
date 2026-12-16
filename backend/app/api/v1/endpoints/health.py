"""Health and readiness probe endpoints."""

from typing import Literal

from fastapi import APIRouter, Depends, Request, Response, status

from app.core.config import Settings, get_settings
from app.db.session import DatabaseManager
from app.schemas.common import ComponentStatus, HealthResponse, ReadinessResponse

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness health check",
)
async def health_check(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Fast liveness endpoint confirming the API process is running."""
    return HealthResponse(
        app=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness check for dependencies",
)
async def readiness_check(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> ReadinessResponse:
    """Report readiness of configuration, database connectivity, and STT engine."""
    db_manager: DatabaseManager | None = getattr(request.app.state, "db", None)
    if db_manager is None:
        db_status = ComponentStatus(status="down", detail="Database manager not initialized")
    else:
        ok, err_detail = await db_manager.ping()
        db_status = ComponentStatus(
            status="up" if ok else "down",
            detail="Connected" if ok else (err_detail or "Database ping failed"),
        )

    components: dict[str, ComponentStatus] = {
        "configuration": ComponentStatus(status="up", detail=f"env={settings.APP_ENV}"),
        "database": db_status,
        "stt_engine": ComponentStatus(
            status="not_configured",
            detail=f"Provider '{settings.STT_PROVIDER}' scheduled for Task 5",
        ),
    }

    overall_status: Literal["ready", "degraded"] = "ready"
    if any(comp.status == "down" for comp in components.values()):
        overall_status = "degraded"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status=overall_status,
        app=settings.APP_NAME,
        version=settings.APP_VERSION,
        stt_provider=settings.STT_PROVIDER,
        components=components,
    )
