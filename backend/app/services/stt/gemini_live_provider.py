"""Optional Gemini API speech-to-text adapter implementing STTProvider."""

import json
import logging
from typing import Any

import numpy as np

from app.core.config import Settings
from app.core.exceptions import STTProcessingError, STTUnavailableError
from app.services.audio_processor import float32_to_wav_bytes
from app.services.stt.base import STTProvider, STTResult, STTSegment

logger = logging.getLogger(__name__)

MULTILINGUAL_STT_PROMPT = (
    "Transcribe the spoken audio verbatim in its original language(s), including mixed "
    "Hindi and English (Hinglish) without translating. "
    "Return ONLY valid JSON with keys: "
    '"text" (string), "primary_language" (ISO 639-1 code or "mixed" or null), '
    'and "detected_languages" (array of ISO 639-1 strings).'
)


class GeminiLiveProvider(STTProvider):
    """Cloud STT adapter backed by Google GenAI multimodal audio transcription."""

    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self._settings = settings
        self._client: Any | None = client

    @property
    def provider_name(self) -> str:
        return "gemini"

    def is_ready(self) -> tuple[bool, str | None]:
        if self._client is not None or self._settings.GEMINI_API_KEY.strip():
            return True, f"model={self._settings.GEMINI_LIVE_MODEL} configured"
        return False, "GEMINI_API_KEY is not configured"

    async def warmup(self) -> None:
        if self._client is not None:
            return
        api_key = self._settings.GEMINI_API_KEY.strip()
        if not api_key:
            raise STTUnavailableError("GEMINI_API_KEY is required for the Gemini STT provider.")
        from google import genai

        self._client = genai.Client(api_key=api_key)

    @staticmethod
    def _parse_response_json(raw_text: str) -> dict[str, Any]:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            lines = [line for line in cleaned.splitlines() if not line.strip().startswith("```")]
            cleaned = "\n".join(lines).strip()
        if not cleaned:
            return {"text": "", "primary_language": None, "detected_languages": []}
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
        return {"text": cleaned, "primary_language": None, "detected_languages": []}

    async def transcribe_audio(
        self,
        audio: np.ndarray,
        *,
        sample_rate: int = 16000,
        language: str | None = None,
        prompt: str | None = None,
        is_final: bool = False,
    ) -> STTResult:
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
        assert self._client is not None

        from google.genai import types

        wav_bytes = float32_to_wav_bytes(audio, sample_rate=sample_rate)
        duration = round(audio.size / float(sample_rate), 3)
        hint = f" Language hint: {language}." if language else ""
        extra_prompt = f" Context: {prompt}." if prompt else ""
        full_prompt = f"{MULTILINGUAL_STT_PROMPT}{hint}{extra_prompt}"

        config_kwargs: dict[str, Any] = {"temperature": 0.0}
        if "transcribe" not in self._settings.GEMINI_LIVE_MODEL.lower():
            config_kwargs["response_mime_type"] = "application/json"

        try:
            response = await self._client.aio.models.generate_content(
                model=self._settings.GEMINI_LIVE_MODEL,
                contents=[
                    full_prompt,
                    types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
                ],
                config=types.GenerateContentConfig(**config_kwargs),
            )
            payload = self._parse_response_json(getattr(response, "text", "") or "")
        except STTUnavailableError:
            raise
        except Exception as exc:
            logger.exception("Gemini STT API call failed: %s", exc)
            raise STTProcessingError(f"Gemini transcription failed: {exc}") from exc

        text = str(payload.get("text") or "").strip()
        raw_langs = payload.get("detected_languages") or []
        detected_languages = [
            str(code).strip().lower() for code in raw_langs if str(code).strip()
        ]
        primary_lang = payload.get("primary_language")
        if primary_lang:
            resolved_primary: str | None = str(primary_lang).strip().lower()
        elif len(detected_languages) > 1:
            resolved_primary = "mixed"
        elif detected_languages:
            resolved_primary = detected_languages[0]
        else:
            resolved_primary = None

        segments = (
            [
                STTSegment(
                    start=0.0,
                    end=duration,
                    text=text,
                    language=resolved_primary,
                    confidence=None,
                )
            ]
            if text
            else []
        )

        return STTResult(
            text=text,
            language=resolved_primary,
            language_probability=None,
            detected_languages=detected_languages,
            segments=segments,
            provider=self.provider_name,
            is_final=is_final,
        )

    async def close(self) -> None:
        if self._client is not None and hasattr(self._client, "close"):
            try:
                self._client.close()
            except Exception:
                logger.debug("Ignoring error closing Gemini client", exc_info=True)
            self._client = None
