"""Self-hosted open-source multilingual STT provider backed by faster-whisper."""

import asyncio
import logging
import math
from pathlib import Path
from typing import Any

import numpy as np

from app.core.config import Settings
from app.core.exceptions import STTProcessingError, STTUnavailableError
from app.services.stt.base import STTProvider, STTResult, STTSegment

logger = logging.getLogger(__name__)


def _logprob_to_confidence(avg_logprob: float | None) -> float | None:
    if avg_logprob is None:
        return None
    confidence = math.exp(avg_logprob)
    return round(min(1.0, max(0.0, confidence)), 3)


def _normalize_language_hint(language: str | None, default_lang: str | None) -> str | None:
    candidate = (language if language is not None else default_lang) or ""
    cleaned = candidate.strip().lower()
    if not cleaned or cleaned in ("auto", "mixed"):
        return None
    return cleaned


class FasterWhisperProvider(STTProvider):
    """Self-deployed faster-whisper engine supporting real-time Hindi + English speech."""

    def __init__(self, settings: Settings, model: Any | None = None) -> None:
        self._settings = settings
        self._model: Any | None = model
        self._load_lock = asyncio.Lock()
        self._infer_semaphore = asyncio.Semaphore(1)

    @property
    def provider_name(self) -> str:
        return "faster_whisper"

    def is_ready(self) -> tuple[bool, str | None]:
        if self._model is not None:
            size = self._settings.WHISPER_MODEL_SIZE
            device = self._settings.WHISPER_DEVICE
            return True, f"model={size} loaded ({device})"
        return (
            True,
            f"model={self._settings.WHISPER_MODEL_SIZE} configured (lazy-load on first stream)",
        )

    def _load_model_sync(self) -> Any:
        from faster_whisper import WhisperModel

        download_root = Path(self._settings.WHISPER_DOWNLOAD_ROOT)
        download_root.mkdir(parents=True, exist_ok=True)
        logger.info(
            "Loading faster-whisper model '%s' (device=%s, compute=%s)",
            self._settings.WHISPER_MODEL_SIZE,
            self._settings.WHISPER_DEVICE,
            self._settings.WHISPER_COMPUTE_TYPE,
        )
        return WhisperModel(
            self._settings.WHISPER_MODEL_SIZE,
            device=self._settings.WHISPER_DEVICE,
            compute_type=self._settings.WHISPER_COMPUTE_TYPE,
            download_root=str(download_root),
        )

    async def warmup(self) -> None:
        """Load the WhisperModel once in a background thread."""
        if self._model is not None:
            return
        async with self._load_lock:
            if self._model is not None:
                return
            try:
                self._model = await asyncio.to_thread(self._load_model_sync)
            except Exception as exc:
                logger.exception("Failed to initialize faster-whisper model: %s", exc)
                raise STTUnavailableError(
                    f"Could not load faster-whisper model '{self._settings.WHISPER_MODEL_SIZE}'."
                ) from exc

    def _transcribe_sync(
        self,
        audio: np.ndarray,
        *,
        language: str | None,
        prompt: str | None,
        is_final: bool,
    ) -> STTResult:
        assert self._model is not None
        kwargs: dict[str, Any] = {
            "language": language,
            "task": "transcribe",
            "beam_size": self._settings.WHISPER_BEAM_SIZE,
            "vad_filter": self._settings.WHISPER_VAD_FILTER,
            "condition_on_previous_text": False,
            "word_timestamps": False,
            "initial_prompt": prompt,
        }
        if self._settings.WHISPER_VAD_FILTER:
            kwargs["vad_parameters"] = {"min_silence_duration_ms": 400}
            kwargs["hallucination_silence_threshold"] = 0.5
        if language is None and self._settings.WHISPER_MULTILINGUAL:
            kwargs["multilingual"] = True

        raw_segments, info = self._model.transcribe(audio, **kwargs)

        segments: list[STTSegment] = []
        text_parts: list[str] = []
        detected_languages: list[str] = []
        seen_languages: set[str] = set()

        overall_lang = getattr(info, "language", None)
        overall_prob = getattr(info, "language_probability", None)

        for seg in raw_segments:
            text = (getattr(seg, "text", "") or "").strip()
            no_speech_prob = getattr(seg, "no_speech_prob", 0.0) or 0.0
            avg_logprob = getattr(seg, "avg_logprob", None)

            if not text:
                continue
            if no_speech_prob > 0.90 and (avg_logprob is None or avg_logprob < -1.5):
                continue

            seg_lang = (getattr(seg, "language", None) or overall_lang or language or "").lower()
            resolved_seg_lang = seg_lang if seg_lang else None
            if resolved_seg_lang and resolved_seg_lang not in seen_languages:
                seen_languages.add(resolved_seg_lang)
                detected_languages.append(resolved_seg_lang)

            segments.append(
                STTSegment(
                    start=float(getattr(seg, "start", 0.0)),
                    end=float(getattr(seg, "end", 0.0)),
                    text=text,
                    language=resolved_seg_lang,
                    confidence=_logprob_to_confidence(avg_logprob),
                )
            )
            text_parts.append(text)

        if not detected_languages and overall_lang:
            detected_languages.append(str(overall_lang).lower())

        primary_lang: str | None
        if len(detected_languages) > 1:
            primary_lang = "mixed"
        elif len(detected_languages) == 1:
            primary_lang = detected_languages[0]
        else:
            primary_lang = str(overall_lang).lower() if overall_lang else None

        return STTResult(
            text=" ".join(text_parts).strip(),
            language=primary_lang,
            language_probability=(
                round(float(overall_prob), 3) if overall_prob is not None else None
            ),
            detected_languages=detected_languages,
            segments=segments,
            provider=self.provider_name,
            is_final=is_final,
        )

    async def transcribe_audio(
        self,
        audio: np.ndarray,
        *,
        sample_rate: int = 16000,
        language: str | None = None,
        prompt: str | None = None,
        is_final: bool = False,
    ) -> STTResult:
        """Run non-blocking multilingual Whisper inference on mono float32 audio."""
        if audio.size == 0:
            return STTResult(
                text="",
                language=None,
                language_probability=None,
                detected_languages=[],
                segments=[],
                provider=self.provider_name,
                is_final=is_final,
            )

        await self.warmup()
        resolved_language = _normalize_language_hint(
            language,
            self._settings.whisper_language_arg,
        )

        async with self._infer_semaphore:
            try:
                return await asyncio.to_thread(
                    self._transcribe_sync,
                    audio,
                    language=resolved_language,
                    prompt=prompt,
                    is_final=is_final,
                )
            except STTUnavailableError:
                raise
            except Exception as exc:
                logger.exception("faster-whisper inference failed: %s", exc)
                raise STTProcessingError(f"Speech-to-text inference failed: {exc}") from exc
