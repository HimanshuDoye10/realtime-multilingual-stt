"""Factory and FastAPI dependency for resolving the configured STT provider."""

from fastapi import Request

from app.core.config import Settings
from app.core.exceptions import ConfigurationError, STTUnavailableError
from app.services.stt.base import STTProvider
from app.services.stt.faster_whisper_provider import FasterWhisperProvider
from app.services.stt.gemini_live_provider import GeminiLiveProvider


def create_stt_provider(settings: Settings) -> STTProvider:
    """Instantiate the configured speech-to-text provider strategy."""
    if settings.STT_PROVIDER == "faster_whisper":
        return FasterWhisperProvider(settings)
    if settings.STT_PROVIDER == "gemini":
        return GeminiLiveProvider(settings)
    raise ConfigurationError(f"Unsupported STT_PROVIDER: '{settings.STT_PROVIDER}'")


def get_stt_provider(request: Request) -> STTProvider:
    """Retrieve the active STT provider instance from FastAPI app state."""
    provider: STTProvider | None = getattr(request.app.state, "stt_provider", None)
    if provider is None:
        raise STTUnavailableError("Speech-to-text provider is not initialized.")
    return provider
