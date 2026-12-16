"""Async SQLAlchemy engine, session management, and health checks."""

import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings
from app.core.exceptions import DatabaseOperationError

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Manages async SQLAlchemy engine and session lifecycle."""

    def __init__(self, settings: Settings) -> None:
        dsn = settings.DATABASE_URL
        assert dsn is not None, "DATABASE_URL must be resolved in Settings"

        engine_kwargs: dict[str, Any] = {
            "echo": settings.DB_ECHO,
            "future": True,
        }
        if not dsn.startswith("sqlite"):
            engine_kwargs["pool_size"] = settings.DB_POOL_SIZE
            engine_kwargs["max_overflow"] = settings.DB_MAX_OVERFLOW
            engine_kwargs["pool_pre_ping"] = True

        self.engine: AsyncEngine = create_async_engine(dsn, **engine_kwargs)
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    async def ping(self) -> tuple[bool, str | None]:
        """Verify database connectivity with a lightweight query."""
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True, None
        except Exception as exc:
            logger.error("Database readiness ping failed: %s", exc)
            return False, str(exc)

    async def close(self) -> None:
        """Dispose connection pool on shutdown."""
        await self.engine.dispose()


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async database session with rollback safety."""
    db_manager: DatabaseManager | None = getattr(request.app.state, "db", None)
    if db_manager is None:
        raise DatabaseOperationError("Database manager is not initialized.")

    async with db_manager.session_factory() as session:
        try:
            yield session
        except SQLAlchemyError as exc:
            await session.rollback()
            logger.exception("Unhandled SQLAlchemy error during request: %s", exc)
            raise DatabaseOperationError() from exc
        except Exception:
            await session.rollback()
            raise
