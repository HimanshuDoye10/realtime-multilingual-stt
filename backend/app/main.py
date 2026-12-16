"""FastAPI application factory and lifespan lifecycle."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.core.middleware import configure_middleware
from app.db.session import DatabaseManager
from app.services.stt import STTProvider, create_stt_provider

logger = logging.getLogger(__name__)


async def _background_warmup(stt_provider: STTProvider) -> None:
    """Warm up the STT provider asynchronously without blocking startup probes."""
    try:
        await stt_provider.warmup()
        logger.info("Background warmup completed for STT provider '%s'", stt_provider.provider_name)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Background STT warmup failed; will retry on first session")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage startup initialization and graceful shutdown cleanup."""
    settings: Settings = app.state.settings
    db_manager = DatabaseManager(settings)
    stt_provider = create_stt_provider(settings)
    app.state.db = db_manager
    app.state.stt_provider = stt_provider

    warmup_task: asyncio.Task[None] | None = None
    if settings.STT_PRELOAD_ON_STARTUP:
        await stt_provider.warmup()
    elif settings.APP_ENV != "test" and settings.STT_PROVIDER == "faster_whisper":
        warmup_task = asyncio.create_task(_background_warmup(stt_provider))

    logger.info(
        "Starting %s v%s (env=%s, stt_provider=%s)",
        settings.APP_NAME,
        settings.APP_VERSION,
        settings.APP_ENV,
        settings.STT_PROVIDER,
    )
    try:
        yield
    finally:
        if warmup_task is not None and not warmup_task.done():
            warmup_task.cancel()
            with suppress(asyncio.CancelledError):
                await warmup_task
        await stt_provider.close()
        await db_manager.close()
        logger.info("Shutting down %s", settings.APP_NAME)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()
    setup_logging(
        log_level=resolved_settings.LOG_LEVEL,
        log_format=resolved_settings.LOG_FORMAT,
    )

    app = FastAPI(
        title=resolved_settings.APP_NAME,
        version=resolved_settings.APP_VERSION,
        debug=resolved_settings.DEBUG,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url=f"{resolved_settings.API_V1_PREFIX}/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.dependency_overrides[get_settings] = lambda: resolved_settings

    configure_middleware(app, resolved_settings)
    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=resolved_settings.API_V1_PREFIX)

    return app


app = create_app()
