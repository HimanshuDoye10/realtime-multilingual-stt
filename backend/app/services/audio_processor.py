"""Audio validation, decoding, energy gating, and streaming buffer utilities."""

import io
import wave
from dataclasses import dataclass
from typing import cast

import av
import numpy as np
from av.audio.frame import AudioFrame
from av.container import InputContainer

from app.core.exceptions import PayloadTooLargeError, ValidationFailedError


@dataclass(frozen=True)
class AudioConfig:
    """Audio processing thresholds and streaming window parameters."""

    sample_rate: int = 16000
    max_chunk_bytes: int = 262144
    min_window_seconds: float = 1.0
    transcription_interval_seconds: float = 1.5
    max_window_seconds: float = 20.0
    silence_rms_threshold: float = 0.008


def validate_audio_chunk(chunk: bytes, *, max_bytes: int) -> None:
    """Validate binary audio chunk size bounds."""
    if not chunk:
        raise ValidationFailedError("Audio chunk cannot be empty.")
    if len(chunk) > max_bytes:
        raise PayloadTooLargeError(
            f"Audio chunk ({len(chunk)} bytes) exceeds max allowed size ({max_bytes} bytes)."
        )


def pcm16_bytes_to_float32(pcm_bytes: bytes) -> np.ndarray:
    """Convert little-endian 16-bit signed PCM bytes into normalized float32 samples."""
    if not pcm_bytes:
        raise ValidationFailedError("PCM audio frame cannot be empty.")
    if len(pcm_bytes) % 2 != 0:
        raise ValidationFailedError(
            "Invalid PCM16 frame length: byte count must be a multiple of 2."
        )
    pcm_int16 = np.frombuffer(pcm_bytes, dtype="<i2")
    return (pcm_int16.astype(np.float32) / 32768.0).copy()


def decode_encoded_audio_to_float32(
    audio_bytes: bytes,
    *,
    target_sample_rate: int = 16000,
) -> np.ndarray:
    """Decode encoded audio (WAV, WebM/Opus, MP3, OGG) into mono float32 samples."""
    if not audio_bytes:
        raise ValidationFailedError("Audio payload cannot be empty.")

    resampler = av.AudioResampler(
        format="flt",
        layout="mono",
        rate=target_sample_rate,
    )
    chunks: list[np.ndarray] = []

    try:
        with av.open(io.BytesIO(audio_bytes), mode="r") as raw_container:
            container = cast(InputContainer, raw_container)
            audio_streams = [s for s in container.streams if s.type == "audio"]
            if not audio_streams:
                raise ValidationFailedError("No audio stream found in uploaded media.")

            for frame in container.decode(audio_streams[0]):
                if not isinstance(frame, AudioFrame):
                    continue
                resampled_frames = resampler.resample(frame)
                for resampled in resampled_frames:
                    arr = resampled.to_ndarray()
                    chunks.append(arr.reshape(-1).astype(np.float32))

            for flushed in resampler.resample(None):
                arr = flushed.to_ndarray()
                chunks.append(arr.reshape(-1).astype(np.float32))
    except ValidationFailedError:
        raise
    except Exception as exc:
        raise ValidationFailedError(f"Unable to decode audio payload: {exc}") from exc

    if not chunks:
        raise ValidationFailedError("Decoded audio contains zero samples.")

    combined = np.concatenate(chunks)
    return np.asarray(np.clip(combined, -1.0, 1.0), dtype=np.float32)


def float32_to_wav_bytes(samples: np.ndarray, *, sample_rate: int = 16000) -> bytes:
    """Encode a mono float32 sample array into an in-memory PCM16 WAV container."""
    if samples.size == 0:
        raise ValidationFailedError("Cannot encode empty audio array to WAV.")
    clipped = np.clip(samples, -1.0, 1.0)
    pcm_int16 = (clipped * 32767.0).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_int16.tobytes())
    return buffer.getvalue()


def compute_rms(samples: np.ndarray) -> float:
    """Calculate root-mean-square energy of an audio frame."""
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


def has_speech_energy(samples: np.ndarray, *, threshold: float) -> bool:
    """Return True when audio frame RMS exceeds the configured silence threshold."""
    return compute_rms(samples) >= threshold


class StreamingAudioBuffer:
    """Maintains a bounded rolling window of live mono float32 audio samples."""

    def __init__(self, config: AudioConfig | None = None) -> None:
        self.config = config or AudioConfig()
        self._buffer = np.empty(0, dtype=np.float32)
        self._total_samples: int = 0
        self._window_start_sample: int = 0
        self._unprocessed_samples: int = 0
        self._last_rms: float = 0.0
        self._speech_detected_since_emit: bool = False

    @property
    def total_duration_seconds(self) -> float:
        """Cumulative audio duration received during the session."""
        return self._total_samples / float(self.config.sample_rate)

    @property
    def window_duration_seconds(self) -> float:
        """Duration of audio currently retained in the rolling inference buffer."""
        return self._buffer.size / float(self.config.sample_rate)

    @property
    def window_offset_seconds(self) -> float:
        """Session timestamp offset where the current rolling buffer begins."""
        return self._window_start_sample / float(self.config.sample_rate)

    @property
    def last_rms(self) -> float:
        """Most recent incoming chunk RMS level."""
        return self._last_rms

    @property
    def total_samples(self) -> int:
        """Absolute number of samples received during the session."""
        return self._total_samples

    @property
    def window_start_sample(self) -> int:
        """Absolute session sample index where the current rolling buffer begins."""
        return self._window_start_sample

    @property
    def has_pending_speech(self) -> bool:
        """True when speech-level audio arrived since the last inference pass."""
        return self._speech_detected_since_emit

    def trim_before(self, absolute_sample: int) -> None:
        """Drop buffered audio before an absolute session sample index.

        Unlike `clear_window`, this keeps audio that arrived after the cut point
        (e.g. while an inference pass was running) and pending-speech state.
        """
        cut = min(max(absolute_sample, self._window_start_sample), self._total_samples)
        drop = cut - self._window_start_sample
        if drop <= 0:
            return
        self._buffer = self._buffer[drop:].copy()
        self._window_start_sample = cut
        self._unprocessed_samples = min(self._unprocessed_samples, self._buffer.size)

    def append_samples(self, samples: np.ndarray) -> float:
        """Append mono float32 samples, enforcing rolling max-window bounds."""
        if samples.size == 0:
            return 0.0

        flat = samples.reshape(-1).astype(np.float32, copy=False)
        self._last_rms = compute_rms(flat)
        if self._last_rms >= self.config.silence_rms_threshold:
            self._speech_detected_since_emit = True

        self._total_samples += flat.size
        self._unprocessed_samples += flat.size
        self._buffer = np.concatenate((self._buffer, flat))

        max_samples = int(self.config.max_window_seconds * self.config.sample_rate)
        if self._buffer.size > max_samples:
            overflow = self._buffer.size - max_samples
            self._buffer = self._buffer[overflow:].copy()
            self._window_start_sample += overflow

        return self._last_rms

    def should_emit_partial(self) -> bool:
        """Return True when enough new speech audio has accumulated for partial STT."""
        min_samples = int(self.config.min_window_seconds * self.config.sample_rate)
        interval_samples = int(self.config.transcription_interval_seconds * self.config.sample_rate)
        return (
            self._buffer.size >= min_samples
            and self._unprocessed_samples >= interval_samples
            and self._speech_detected_since_emit
        )

    def get_window_audio(self) -> tuple[np.ndarray, float]:
        """Return a copy of the current inference audio window and its start offset."""
        return self._buffer.copy(), self.window_offset_seconds

    def mark_processed(self) -> None:
        """Reset pending sample counter after running an inference pass."""
        self._unprocessed_samples = 0
        self._speech_detected_since_emit = False

    def clear_window(self, *, keep_tail_seconds: float = 0.0) -> None:
        """Trim or clear the active inference buffer after finalizing an utterance."""
        keep_samples = max(0, int(keep_tail_seconds * self.config.sample_rate))
        if keep_samples > 0 and self._buffer.size > keep_samples:
            trimmed = self._buffer.size - keep_samples
            self._buffer = self._buffer[trimmed:].copy()
            self._window_start_sample += trimmed
        else:
            self._window_start_sample = self._total_samples
            self._buffer = np.empty(0, dtype=np.float32)
        self._unprocessed_samples = 0
        self._speech_detected_since_emit = False
