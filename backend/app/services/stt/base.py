"""Abstract speech-to-text provider interface and normalized output dataclasses."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class STTSegment:
    """Normalized timed speech segment returned by any STT provider."""

    start: float
    end: float
    text: str
    language: str | None = None
    confidence: float | None = None

    def to_dict(self) -> dict[str, object]:
        """Serialize segment into a JSON-compatible dictionary."""
        return {
            "start": round(self.start, 3),
            "end": round(self.end, 3),
            "text": self.text,
            "language": self.language,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class STTResult:
    """Unified transcription response returned by an STT provider."""

    text: str
    language: str | None
    language_probability: float | None
    detected_languages: list[str] = field(default_factory=list)
    segments: list[STTSegment] = field(default_factory=list)
    provider: str = "unknown"
    is_final: bool = False


class STTProvider(ABC):
    """Strategy interface for real-time multilingual speech-to-text providers."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Unique identifier for this STT provider."""

    @abstractmethod
    async def warmup(self) -> None:
        """Initialize or preload underlying model/client resources."""

    @abstractmethod
    def is_ready(self) -> tuple[bool, str | None]:
        """Return readiness status and diagnostic detail."""

    @abstractmethod
    async def transcribe_audio(
        self,
        audio: np.ndarray,
        *,
        sample_rate: int = 16000,
        language: str | None = None,
        prompt: str | None = None,
        is_final: bool = False,
    ) -> STTResult:
        """Transcribe a mono float32 audio array into normalized multilingual text."""

    async def close(self) -> None:
        """Release resources cleanly on application shutdown."""
        return None
