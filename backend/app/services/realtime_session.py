"""Stateful manager for a single real-time multilingual transcription session."""

import asyncio
import uuid
from dataclasses import dataclass

import numpy as np

from app.core.config import Settings
from app.core.exceptions import PayloadTooLargeError
from app.services.audio_processor import (
    AudioConfig,
    StreamingAudioBuffer,
    decode_encoded_audio_to_float32,
    pcm16_bytes_to_float32,
    validate_audio_chunk,
)
from app.services.stt.base import STTProvider, STTResult, STTSegment


@dataclass
class SessionOutcome:
    """Finalized transcript artifacts ready for emission and DB persistence."""

    full_text: str
    primary_language: str | None
    detected_languages: list[str]
    segments: list[dict[str, object]]
    duration_seconds: float
    provider: str


def _merge_languages(existing: list[str], additions: list[str]) -> list[str]:
    merged = list(existing)
    seen = set(existing)
    for code in additions:
        cleaned = code.strip().lower()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            merged.append(cleaned)
    return merged


def _resolve_primary_language(
    detected_languages: list[str],
    fallback_language: str | None = None,
) -> str | None:
    if len(detected_languages) > 1:
        return "mixed"
    if len(detected_languages) == 1:
        return detected_languages[0]
    return fallback_language


class RealtimeTranscriptionSession:
    """Coordinates rolling audio buffering, pause commitment, and STT calls."""

    PAUSE_COMMIT_SECONDS = 1.2
    MAX_ACTIVE_WINDOW_SECONDS = 16.0

    def __init__(
        self,
        *,
        settings: Settings,
        stt_provider: STTProvider,
        session_id: str | None = None,
    ) -> None:
        self.session_id = session_id or uuid.uuid4().hex
        self.settings = settings
        self.stt_provider = stt_provider

        self.title: str | None = None
        self.language: str | None = settings.whisper_language_arg
        self.audio_format: str = "pcm_s16le"
        self.sample_rate: int = settings.AUDIO_SAMPLE_RATE
        self.auto_save: bool = True

        self._buffer = StreamingAudioBuffer(self._build_audio_config(self.sample_rate))
        self._committed_parts: list[str] = []
        self._committed_segments: list[STTSegment] = []
        self._detected_languages: list[str] = []

        self._interim_text: str = ""
        self._interim_segments: list[STTSegment] = []
        self._interim_languages: list[str] = []
        self._silence_duration_seconds: float = 0.0
        self._infer_lock = asyncio.Lock()

    @property
    def total_duration_seconds(self) -> float:
        """Cumulative audio duration processed in this session."""
        return self._buffer.total_duration_seconds

    def _build_audio_config(self, sample_rate: int) -> AudioConfig:
        return AudioConfig(
            sample_rate=sample_rate,
            max_chunk_bytes=self.settings.MAX_AUDIO_CHUNK_BYTES,
            min_window_seconds=self.settings.MIN_AUDIO_WINDOW_SECONDS,
            transcription_interval_seconds=self.settings.TRANSCRIPTION_INTERVAL_SECONDS,
            max_window_seconds=20.0,
            silence_rms_threshold=self.settings.SILENCE_RMS_THRESHOLD,
        )

    def configure(
        self,
        *,
        title: str | None = None,
        language: str | None = None,
        audio_format: str = "pcm_s16le",
        sample_rate: int = 16000,
        auto_save: bool = True,
    ) -> None:
        """Apply client session parameters and rebuild buffer if sample rate changed."""
        self.title = title
        self.language = language
        self.audio_format = audio_format
        self.auto_save = auto_save
        if sample_rate != self.sample_rate:
            self.sample_rate = sample_rate
            self._buffer = StreamingAudioBuffer(self._build_audio_config(sample_rate))

    def _decode_chunk(self, chunk: bytes) -> np.ndarray:
        validate_audio_chunk(chunk, max_bytes=self.settings.MAX_AUDIO_CHUNK_BYTES)
        if self.audio_format == "encoded":
            return decode_encoded_audio_to_float32(chunk, target_sample_rate=self.sample_rate)
        return pcm16_bytes_to_float32(chunk)

    def _offset_segments(
        self,
        result: STTResult,
        offset_seconds: float,
    ) -> list[STTSegment]:
        return [
            STTSegment(
                start=round(seg.start + offset_seconds, 3),
                end=round(seg.end + offset_seconds, 3),
                text=seg.text,
                language=seg.language,
                confidence=seg.confidence,
            )
            for seg in result.segments
        ]

    def _commit_current_interim(self, *, keep_tail_seconds: float = 0.25) -> None:
        if self._interim_text:
            self._committed_parts.append(self._interim_text)
            self._committed_segments.extend(self._interim_segments)
            self._detected_languages = _merge_languages(
                self._detected_languages,
                self._interim_languages,
            )
        self._interim_text = ""
        self._interim_segments = []
        self._interim_languages = []
        self._silence_duration_seconds = 0.0
        self._buffer.clear_window(keep_tail_seconds=keep_tail_seconds)

    def current_snapshot(self) -> dict[str, object]:
        """Build combined committed + interim transcript state for partial events."""
        committed_text = " ".join(self._committed_parts).strip()
        full_parts = [p for p in (committed_text, self._interim_text) if p]
        full_text = " ".join(full_parts).strip()
        all_languages = _merge_languages(self._detected_languages, self._interim_languages)
        all_segments = [
            seg.to_dict() for seg in (*self._committed_segments, *self._interim_segments)
        ]

        return {
            "session_id": self.session_id,
            "committed_text": committed_text,
            "interim_text": self._interim_text,
            "full_text": full_text,
            "primary_language": _resolve_primary_language(all_languages),
            "detected_languages": all_languages,
            "segments": all_segments,
            "duration_seconds": round(self._buffer.total_duration_seconds, 3),
            "rms": round(self._buffer.last_rms, 5),
        }

    def ingest_audio_chunk(self, chunk: bytes) -> tuple[dict[str, object] | None, bool]:
        """Validate, decode, and buffer one audio frame without blocking on STT.

        Returns `(committed_snapshot_or_none, should_run_stt)`.
        """
        samples = self._decode_chunk(chunk)
        rms = self._buffer.append_samples(samples)
        chunk_seconds = samples.size / float(self.sample_rate)

        if self._buffer.total_duration_seconds > self.settings.MAX_SESSION_DURATION_SECONDS:
            raise PayloadTooLargeError(
                f"Session exceeded maximum duration of "
                f"{self.settings.MAX_SESSION_DURATION_SECONDS} seconds."
            )

        if rms < self.settings.SILENCE_RMS_THRESHOLD:
            self._silence_duration_seconds += chunk_seconds
        else:
            self._silence_duration_seconds = 0.0

        # Commit finished utterance when inference is idle on natural pause or long window
        if self._interim_text and not self._infer_lock.locked():
            if self._silence_duration_seconds >= self.PAUSE_COMMIT_SECONDS:
                self._commit_current_interim(keep_tail_seconds=0.0)
                return self.current_snapshot(), False
            if self._buffer.window_duration_seconds >= self.MAX_ACTIVE_WINDOW_SECONDS:
                self._commit_current_interim(keep_tail_seconds=0.25)
                return self.current_snapshot(), False

        return None, self._buffer.should_emit_partial()

    async def run_pending_transcription(self) -> dict[str, object] | None:
        """Run one non-blocking STT inference pass on the buffered window if due."""
        async with self._infer_lock:
            if not self._buffer.should_emit_partial():
                return None

            window_audio, offset = self._buffer.get_window_audio()
            self._buffer.mark_processed()

            result = await self.stt_provider.transcribe_audio(
                window_audio,
                sample_rate=self.sample_rate,
                language=self.language,
                is_final=False,
            )

            if result.text:
                self._interim_text = result.text
                self._interim_segments = self._offset_segments(result, offset)
                self._interim_languages = result.detected_languages

            return self.current_snapshot()

    async def process_audio_chunk(self, chunk: bytes) -> dict[str, object] | None:
        """Ingest one audio frame and run STT inline when due."""
        committed_snapshot, should_infer = self.ingest_audio_chunk(chunk)
        if committed_snapshot is not None:
            return committed_snapshot
        if not should_infer:
            return None
        return await self.run_pending_transcription()

    async def finalize(self) -> SessionOutcome:
        """Run final STT pass on remaining buffered audio and return merged output."""
        async with self._infer_lock:
            window_audio, offset = self._buffer.get_window_audio()
            min_final_samples = int(self.sample_rate * 0.2)

            if window_audio.size >= min_final_samples and (
                np.sqrt(np.mean(np.square(window_audio, dtype=np.float64)))
                >= self.settings.SILENCE_RMS_THRESHOLD * 0.5
            ):
                result = await self.stt_provider.transcribe_audio(
                    window_audio,
                    sample_rate=self.sample_rate,
                    language=self.language,
                    is_final=True,
                )
                if result.text:
                    self._interim_text = result.text
                    self._interim_segments = self._offset_segments(result, offset)
                    self._interim_languages = result.detected_languages

            self._commit_current_interim(keep_tail_seconds=0.0)
            full_text = " ".join(self._committed_parts).strip()

            return SessionOutcome(
                full_text=full_text,
                primary_language=_resolve_primary_language(self._detected_languages),
                detected_languages=list(self._detected_languages),
                segments=[seg.to_dict() for seg in self._committed_segments],
                duration_seconds=round(self._buffer.total_duration_seconds, 3),
                provider=self.stt_provider.provider_name,
            )
