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
    """Coordinates rolling audio buffering, pause commitment, and STT calls.

    Commit strategy (keeps the live window short so each STT pass stays fast and
    no audio is ever silently dropped):
      * after every pass, all but the last returned segment are complete and get
        committed; the buffer is trimmed to the end of the last committed segment
      * a natural pause commits everything once the pass has covered the speech
      * a window longer than MAX_ACTIVE_WINDOW_SECONDS is force-committed
    """

    PAUSE_COMMIT_SECONDS = 1.2
    # Hindi output often arrives as one long segment (no early commits) and costs ~3x
    # the decoder tokens of English, so the live window is capped tightly.
    MAX_ACTIVE_WINDOW_SECONDS = 6.0
    SILENCE_PREROLL_SECONDS = 0.5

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
        self._force_pass: bool = False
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
            max_window_seconds=30.0,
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

    def _seconds_to_sample(self, seconds: float) -> int:
        return int(round(seconds * self.sample_rate))

    def _silence_started_at_sample(self) -> int:
        """Absolute sample index where the current run of silence began."""
        return self._buffer.total_samples - self._seconds_to_sample(
            self._silence_duration_seconds
        )

    def _trim_to_preroll(self) -> None:
        """Drop buffered silence, keeping a short pre-roll before the next utterance."""
        preroll = self._seconds_to_sample(self.SILENCE_PREROLL_SECONDS)
        self._buffer.trim_before(self._buffer.total_samples - preroll)

    def _set_interim(self, result: STTResult, segments: list[STTSegment]) -> None:
        self._interim_text = result.text.strip()
        self._interim_segments = segments
        self._interim_languages = list(result.detected_languages)

    def _commit_current_interim(self) -> None:
        """Move the interim hypothesis into committed text (buffer is trimmed by caller)."""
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

    def _commit_segments(self, segments: list[STTSegment]) -> None:
        text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
        if not text:
            return
        self._committed_parts.append(text)
        self._committed_segments.extend(segments)
        self._detected_languages = _merge_languages(
            self._detected_languages,
            [seg.language for seg in segments if seg.language],
        )

    def _apply_partial_result(
        self,
        result: STTResult,
        *,
        offset_seconds: float,
        window_end_sample: int,
        window_seconds: float,
    ) -> None:
        """Update interim text from one pass and commit whatever is now final."""
        segments = self._offset_segments(result, offset_seconds)
        has_text = bool(result.text.strip())
        if has_text:
            self._set_interim(result, segments)

        # Speaker paused and this pass already covered all of the speech.
        if (
            self._silence_duration_seconds >= self.PAUSE_COMMIT_SECONDS
            and self._silence_started_at_sample() <= window_end_sample
        ):
            self._commit_current_interim()
            self._trim_to_preroll()
            return

        if not has_text:
            return

        if len(segments) >= 2:
            # Every segment but the last is a finished sentence/phrase: commit it and
            # cut the audio there so the next pass only re-reads the open phrase.
            done, last = segments[:-1], segments[-1]
            self._commit_segments(done)
            self._interim_text = last.text.strip()
            self._interim_segments = [last]
            self._interim_languages = (
                [last.language] if last.language else list(result.detected_languages)
            )
            self._buffer.trim_before(self._seconds_to_sample(done[-1].end))
        elif window_seconds >= self.MAX_ACTIVE_WINDOW_SECONDS:
            # One very long phrase: commit it and keep only audio Whisper hasn't covered.
            cut = self._seconds_to_sample(segments[-1].end) if segments else window_end_sample
            self._commit_current_interim()
            self._buffer.trim_before(min(cut, window_end_sample))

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

        # Pause handling while no pass is running (in-pass commits cover the busy case).
        if (
            not self._infer_lock.locked()
            and self._silence_duration_seconds >= self.PAUSE_COMMIT_SECONDS
        ):
            if self._buffer.has_pending_speech:
                # Words were spoken after the last pass: transcribe them before committing.
                self._force_pass = True
                return None, True
            if self._interim_text:
                self._commit_current_interim()
                self._trim_to_preroll()
                return self.current_snapshot(), False
            self._trim_to_preroll()
            return None, False

        return None, self._buffer.should_emit_partial()

    async def run_pending_transcription(self) -> dict[str, object] | None:
        """Run one non-blocking STT inference pass on the buffered window if due."""
        async with self._infer_lock:
            if not (self._force_pass or self._buffer.should_emit_partial()):
                return None
            self._force_pass = False

            window_audio, offset = self._buffer.get_window_audio()
            if window_audio.size == 0:
                return None
            window_end_sample = self._buffer.window_start_sample + window_audio.size
            self._buffer.mark_processed()

            result = await self.stt_provider.transcribe_audio(
                window_audio,
                sample_rate=self.sample_rate,
                language=self.language,
                is_final=False,
            )

            self._apply_partial_result(
                result,
                offset_seconds=offset,
                window_end_sample=window_end_sample,
                window_seconds=window_audio.size / float(self.sample_rate),
            )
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

            # Only re-transcribe if speech arrived after the last pass; otherwise the
            # current interim already covers it and Stop returns immediately.
            if self._buffer.has_pending_speech and window_audio.size >= min_final_samples:
                result = await self.stt_provider.transcribe_audio(
                    window_audio,
                    sample_rate=self.sample_rate,
                    language=self.language,
                    is_final=True,
                )
                if result.text.strip():
                    self._set_interim(result, self._offset_segments(result, offset))

            self._commit_current_interim()
            self._buffer.clear_window()
            full_text = " ".join(self._committed_parts).strip()

            return SessionOutcome(
                full_text=full_text,
                primary_language=_resolve_primary_language(self._detected_languages),
                detected_languages=list(self._detected_languages),
                segments=[seg.to_dict() for seg in self._committed_segments],
                duration_seconds=round(self._buffer.total_duration_seconds, 3),
                provider=self.stt_provider.provider_name,
            )
