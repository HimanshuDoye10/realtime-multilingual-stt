"""Self-hosted open-source multilingual STT provider backed by faster-whisper."""

import asyncio
import logging
import math
import re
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


class _LanguageDetectionRecorder:
    """Transparent proxy over the CTranslate2 Whisper model that records detections.

    With `multilingual=True` faster-whisper detects the language of every 30s chunk
    from the encoder output it already computed for decoding. Recording those results
    lets us skip `language=None`, which would run a *second* full encoder pass just
    for upfront language detection (roughly doubling CPU latency per live update).
    """

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.detections: list[tuple[str, float]] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def detect_language(self, *args: Any, **kwargs: Any) -> Any:
        results = self._inner.detect_language(*args, **kwargs)
        try:
            token, probability = results[0][0]
            self.detections.append((str(token).strip("<|>").lower(), float(probability)))
        except (IndexError, TypeError, ValueError):
            logger.debug("Unexpected detect_language result shape", exc_info=True)
        return results


# Whisper encodes audio in 30s chunks of 3000 mel frames; Segment.seek is in frames.
_FRAMES_PER_CHUNK = 3000

# Decoder budget per second of audio. Natural Hindi speech measured ~10 tokens/s
# (Devanagari costs ~5.4 tokens/word vs ~1.7 for English). Live previews get a tight
# budget so a repetition loop can't turn one update into seconds of decoding (any
# truncated tail is re-read by the next pass); the final pass gets more headroom.
_LIVE_TOKENS_PER_SECOND = 14
_FINAL_TOKENS_PER_SECOND = 20
_TOKEN_BUDGET_FLOOR = 16
_TOKEN_BUDGET_CEILING = 400  # must stay below Whisper's 448-token context with the prompt
_FINAL_TEMPERATURES = (0.0, 0.2)

# A short unit (1-4 chars) repeated 4+ times, or a longer one (5-24 chars) repeated
# 3+ times, at the very end of a hypothesis: Whisper looping on a word cut off at the
# edge of a live window (e.g. "स्वाग़्ट्ट्ट्ट्ट").
_TRAILING_LOOP_RE = re.compile(r"(?:(.{1,4}?)\1{3,}|(.{5,24}?)\2{2,})\s*$", re.DOTALL)


def _strip_trailing_loop(text: str) -> str:
    cleaned = text
    for _ in range(3):
        trimmed = _TRAILING_LOOP_RE.sub("", cleaned).rstrip()
        if trimmed == cleaned:
            break
        cleaned = trimmed
    return cleaned


def _token_budget(duration_seconds: float, *, is_final: bool) -> int:
    rate = _FINAL_TOKENS_PER_SECOND if is_final else _LIVE_TOKENS_PER_SECOND
    budget = int(duration_seconds * rate) + _TOKEN_BUDGET_FLOOR
    return max(_TOKEN_BUDGET_FLOOR, min(_TOKEN_BUDGET_CEILING, budget))


class FasterWhisperProvider(STTProvider):
    """Self-deployed faster-whisper engine supporting real-time Hindi + English speech."""

    def __init__(self, settings: Settings, model: Any | None = None) -> None:
        self._settings = settings
        self._model: Any | None = model
        self._lang_recorder: _LanguageDetectionRecorder | None = None
        self._load_lock = asyncio.Lock()
        self._infer_semaphore = asyncio.Semaphore(1)
        if model is not None:
            self._install_language_recorder()

    def _install_language_recorder(self) -> None:
        inner = getattr(self._model, "model", None)
        if inner is None or not callable(getattr(inner, "detect_language", None)):
            return
        if isinstance(inner, _LanguageDetectionRecorder):
            self._lang_recorder = inner
            return
        self._lang_recorder = _LanguageDetectionRecorder(inner)
        self._model.model = self._lang_recorder  # type: ignore[union-attr]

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
                self._install_language_recorder()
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
        recorder = self._lang_recorder
        # Auto mode with a recorder: pass a placeholder language so faster-whisper skips
        # its separate detection encode; multilingual=True then detects the real
        # language from the decoding encoder output (captured by the recorder).
        single_pass_auto = (
            language is None and self._settings.WHISPER_MULTILINGUAL and recorder is not None
        )
        if recorder is not None:
            recorder.detections.clear()

        kwargs: dict[str, Any] = {
            "language": "en" if single_pass_auto else language,
            "task": "transcribe",
            # Greedy decoding keeps live partials fast; the final pass uses full beam.
            "beam_size": self._settings.WHISPER_BEAM_SIZE if is_final else 1,
            "vad_filter": self._settings.WHISPER_VAD_FILTER,
            "condition_on_previous_text": False,
            "word_timestamps": False,
            "initial_prompt": prompt,
            # Live previews are replaced within a second, so temperature-fallback retries
            # (up to 6 full re-decodes) are pure latency; the final pass may retry briefly.
            "temperature": list(_FINAL_TEMPERATURES) if is_final else 0.0,
            "max_new_tokens": _token_budget(audio.size / 16000.0, is_final=is_final),
        }
        if self._settings.WHISPER_VAD_FILTER:
            kwargs["vad_parameters"] = {"min_silence_duration_ms": 400}
            kwargs["hallucination_silence_threshold"] = 0.5
        if language is None and self._settings.WHISPER_MULTILINGUAL:
            kwargs["multilingual"] = True

        raw_segments, info = self._model.transcribe(audio, **kwargs)
        # Segments are generated lazily; materialize so per-chunk detections exist.
        raw_segments = list(raw_segments)

        segments: list[STTSegment] = []
        text_parts: list[str] = []
        detected_languages: list[str] = []
        seen_languages: set[str] = set()

        overall_lang = getattr(info, "language", None)
        overall_prob = getattr(info, "language_probability", None)
        chunk_languages: list[str] = []
        if single_pass_auto and recorder is not None:
            chunk_languages = [lang for lang, _ in recorder.detections]
            if recorder.detections:
                overall_lang, overall_prob = max(recorder.detections, key=lambda d: d[1])
            else:
                overall_lang, overall_prob = None, None

        for seg in raw_segments:
            text = _strip_trailing_loop((getattr(seg, "text", "") or "").strip())
            no_speech_prob = getattr(seg, "no_speech_prob", 0.0) or 0.0
            avg_logprob = getattr(seg, "avg_logprob", None)

            if not text:
                continue
            if no_speech_prob > 0.90 and (avg_logprob is None or avg_logprob < -1.5):
                continue

            chunk_lang: str | None = None
            if chunk_languages:
                chunk_idx = int(getattr(seg, "seek", 0) or 0) // _FRAMES_PER_CHUNK
                chunk_lang = chunk_languages[min(max(chunk_idx, 0), len(chunk_languages) - 1)]
            seg_lang = (
                getattr(seg, "language", None) or chunk_lang or overall_lang or language or ""
            ).lower()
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
