"""ORM models registry for Alembic metadata discovery."""

from app.db.base import Base
from app.models.transcription import Transcription, TranscriptionStatus

__all__ = ["Base", "Transcription", "TranscriptionStatus"]
