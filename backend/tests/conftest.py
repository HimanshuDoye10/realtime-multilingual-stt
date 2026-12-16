"""Shared pytest fixtures for database-backed API integration tests."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from app.models import Base
from httpx import ASGITransport, AsyncClient


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Create isolated test settings backed by a temporary SQLite database."""
    db_file = tmp_path / "test_transcriptions.db"
    return Settings.model_validate(
        {
            "APP_ENV": "test",
            "DEBUG": False,
            "LOG_LEVEL": "WARNING",
            "LOG_FORMAT": "console",
            "DATABASE_URL": f"sqlite+aiosqlite:///{db_file.as_posix()}",
        }
    )


@pytest.fixture
async def api_client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    """Yield an AsyncClient wired to a fresh FastAPI app with initialized DB schema."""
    app = create_app(test_settings)
    db_manager = DatabaseManager(test_settings)
    async with db_manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    app.state.db = db_manager

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
    finally:
        await db_manager.close()
