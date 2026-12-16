"""Speech-to-text service interfaces and provider factory exports."""

from app.services.stt.base import STTProvider, STTResult, STTSegment
from app.services.stt.factory import create_stt_provider, get_stt_provider
from app.services.stt.faster_whisper_provider import FasterWhisperProvider
from app.services.stt.gemini_live_provider import GeminiLiveProvider

__all__ = [
    "FasterWhisperProvider",
    "GeminiLiveProvider",
    "STTProvider",
    "STTResult",
    "STTSegment",
    "create_stt_provider",
    "get_stt_provider",
]
