"""Unit tests for audio processing, VAD/buffer windowing, and STT providers."""

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from app.core.config import Settings
from app.core.exceptions import (
    PayloadTooLargeError,
    STTProcessingError,
    STTUnavailableError,
    ValidationFailedError,
)
from app.services.audio_processor import (
    AudioConfig,
    StreamingAudioBuffer,
    compute_rms,
    decode_encoded_audio_to_float32,
    float32_to_wav_bytes,
    has_speech_energy,
    pcm16_bytes_to_float32,
    validate_audio_chunk,
)
from app.services.stt import (
    FasterWhisperProvider,
    GeminiLiveProvider,
    create_stt_provider,
)


def _make_settings(**overrides: Any) -> Settings:
    data: dict[str, Any] = {
        "APP_ENV": "test",
        "DEBUG": False,
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
        "STT_PROVIDER": "faster_whisper",
        "WHISPER_MODEL_SIZE": "small",
        "WHISPER_VAD_FILTER": True,
        "WHISPER_MULTILINGUAL": True,
    }
    data.update(overrides)
    return Settings.model_validate(data)


class TestAudioProcessor:
    """Validate audio chunk validation, conversion, decoding, and rolling buffer."""

    def test_validate_audio_chunk_bounds(self) -> None:
        with pytest.raises(ValidationFailedError):
            validate_audio_chunk(b"", max_bytes=1024)

        with pytest.raises(PayloadTooLargeError):
            validate_audio_chunk(b"x" * 2048, max_bytes=1024)

        validate_audio_chunk(b"x" * 512, max_bytes=1024)

    def test_pcm16_roundtrip_and_odd_length_rejection(self) -> None:
        with pytest.raises(ValidationFailedError):
            pcm16_bytes_to_float32(b"\x01\x02\x03")

        tone = np.array([0, 16384, -16384, 32767], dtype="<i2").tobytes()
        samples = pcm16_bytes_to_float32(tone)
        assert samples.dtype == np.float32
        assert np.isclose(samples[1], 0.5, atol=1e-4)
        assert np.isclose(samples[2], -0.5, atol=1e-4)

    def test_wav_encode_and_pyav_decode_roundtrip(self) -> None:
        t = np.linspace(0, 0.25, 4000, endpoint=False, dtype=np.float32)
        sine = (0.4 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)

        wav_bytes = float32_to_wav_bytes(sine, sample_rate=16000)
        decoded = decode_encoded_audio_to_float32(wav_bytes, target_sample_rate=16000)

        assert decoded.dtype == np.float32
        assert len(decoded) == pytest.approx(4000, abs=10)
        assert compute_rms(decoded) > 0.2

    def test_corrupt_audio_raises_validation_error(self) -> None:
        with pytest.raises(ValidationFailedError):
            decode_encoded_audio_to_float32(b"not valid audio container bytes")

    def test_silence_gate_and_streaming_buffer_window(self) -> None:
        cfg = AudioConfig(
            sample_rate=16000,
            min_window_seconds=1.0,
            transcription_interval_seconds=0.5,
            max_window_seconds=2.0,
            silence_rms_threshold=0.01,
        )
        buf = StreamingAudioBuffer(cfg)

        silence = np.zeros(8000, dtype=np.float32)
        buf.append_samples(silence)
        assert not has_speech_energy(silence, threshold=0.01)
        assert not buf.should_emit_partial()

        speech = np.full(16000, 0.2, dtype=np.float32)
        buf.append_samples(speech)
        assert buf.should_emit_partial()
        window, offset = buf.get_window_audio()
        assert len(window) == 24000
        assert offset == 0.0

        buf.mark_processed()
        assert not buf.should_emit_partial()

        # Pushing another 1.5s trims oldest samples beyond max_window_seconds=2.0s
        buf.append_samples(np.full(24000, 0.2, dtype=np.float32))
        assert buf.total_duration_seconds == pytest.approx(3.0)
        assert buf.window_duration_seconds == pytest.approx(2.0)
        assert buf.window_offset_seconds == pytest.approx(1.0)


class TestFasterWhisperProvider:
    """Test self-hosted multilingual Whisper adapter with mocked model."""

    async def test_transcribes_mixed_hindi_and_english_segments(self) -> None:
        captured_kwargs: dict[str, Any] = {}

        class FakeWhisperModel:
            def transcribe(self, audio: np.ndarray, **kwargs: Any) -> tuple[list[Any], Any]:
                captured_kwargs.update(kwargs)
                segments = [
                    SimpleNamespace(
                        start=0.0,
                        end=1.4,
                        text=" नमस्ते दोस्तों ",
                        language="hi",
                        avg_logprob=-0.12,
                        no_speech_prob=0.05,
                    ),
                    SimpleNamespace(
                        start=1.4,
                        end=3.1,
                        text=" welcome to real-time STT ",
                        language="en",
                        avg_logprob=-0.08,
                        no_speech_prob=0.02,
                    ),
                    SimpleNamespace(
                        start=3.1,
                        end=3.5,
                        text="noise",
                        language="en",
                        avg_logprob=-2.1,
                        no_speech_prob=0.95,
                    ),
                ]
                info = SimpleNamespace(language="hi", language_probability=0.88)
                return segments, info

        provider = FasterWhisperProvider(_make_settings(), model=FakeWhisperModel())
        audio = np.full(16000, 0.1, dtype=np.float32)
        result = await provider.transcribe_audio(audio, is_final=True)

        assert captured_kwargs["task"] == "transcribe"
        assert captured_kwargs["language"] is None
        assert captured_kwargs["multilingual"] is True
        assert result.text == "नमस्ते दोस्तों welcome to real-time STT"
        assert result.language == "mixed"
        assert result.detected_languages == ["hi", "en"]
        assert len(result.segments) == 2
        assert result.segments[0].confidence is not None
        assert result.is_final is True
        assert result.provider == "faster_whisper"

    async def test_auto_language_uses_single_encoder_pass_and_fast_partials(self) -> None:
        captured: list[dict[str, Any]] = []

        class FakeCT2Whisper:
            is_multilingual = True

            def detect_language(self, encoder_output: Any) -> list[list[tuple[str, float]]]:
                return [[("<|hi|>", 0.91), ("<|en|>", 0.06)]]

        class FakeWhisperModel:
            def __init__(self) -> None:
                self.model = FakeCT2Whisper()

            def transcribe(self, audio: np.ndarray, **kwargs: Any) -> tuple[list[Any], Any]:
                captured.append(kwargs)
                # Real faster-whisper detects the language per segment from the same
                # encoder output when multilingual=True.
                if kwargs.get("multilingual"):
                    self.model.detect_language(None)
                segments = [
                    SimpleNamespace(
                        start=0.0, end=1.2, text=" नमस्ते दोस्तों ", seek=0,
                        avg_logprob=-0.1, no_speech_prob=0.02,
                    )
                ]
                return segments, SimpleNamespace(
                    language=kwargs["language"], language_probability=1.0
                )

        provider = FasterWhisperProvider(
            _make_settings(WHISPER_BEAM_SIZE=3), model=FakeWhisperModel()
        )
        audio = np.full(16000, 0.1, dtype=np.float32)

        partial = await provider.transcribe_audio(audio, is_final=False)
        final = await provider.transcribe_audio(audio, is_final=True)

        # A concrete language skips faster-whisper's separate detect_language() encode.
        assert captured[0]["language"] is not None
        assert captured[0]["multilingual"] is True
        assert partial.language == "hi"
        assert partial.detected_languages == ["hi"]
        assert partial.language_probability == 0.91
        assert partial.segments[0].language == "hi"
        # Greedy decoding for live partials, configured beam for the final pass.
        assert captured[0]["beam_size"] == 1
        assert captured[1]["beam_size"] == 3
        assert final.language == "hi"

    async def test_live_partials_bound_decoding_cost(self) -> None:
        captured: list[dict[str, Any]] = []

        class LoopingModel:
            def transcribe(self, audio: np.ndarray, **kwargs: Any) -> tuple[list[Any], Any]:
                captured.append(kwargs)
                # Audio cut mid-word makes Whisper loop on a syllable (seen with Hindi).
                segments = [
                    SimpleNamespace(
                        start=0.0, end=4.0, seek=0,
                        text=" नमस्ते दोस्तों आपका स्वाग़्ट्ट्ट्ट्ट्ट्ट्ट्ट्ट्ट्ट",
                        avg_logprob=-0.4, no_speech_prob=0.02,
                    )
                ]
                return segments, SimpleNamespace(language="hi", language_probability=0.9)

        provider = FasterWhisperProvider(_make_settings(), model=LoopingModel())
        four_seconds = np.full(16000 * 4, 0.1, dtype=np.float32)

        partial = await provider.transcribe_audio(four_seconds, language="hi", is_final=False)
        await provider.transcribe_audio(four_seconds, language="hi", is_final=True)

        live, final = captured
        # No temperature-fallback retries for throwaway live previews...
        assert live["temperature"] == 0.0
        # ...and the decoder can't run away far past what 4s of speech could contain.
        assert 40 <= live["max_new_tokens"] <= 120
        # The final pass may retry once or twice for quality, still bounded.
        assert len(final["temperature"]) > 1
        assert final["max_new_tokens"] <= 400
        # Repetition-loop garbage is trimmed from the hypothesis.
        assert partial.text == "नमस्ते दोस्तों आपका स्वाग़"
        assert partial.segments[0].text == "नमस्ते दोस्तों आपका स्वाग़"

    async def test_wraps_inference_exceptions_as_stt_processing_error(self) -> None:
        class BrokenModel:
            def transcribe(self, audio: np.ndarray, **kwargs: Any) -> tuple[list[Any], Any]:
                raise RuntimeError("CTranslate2 failure")

        provider = FasterWhisperProvider(_make_settings(), model=BrokenModel())
        with pytest.raises(STTProcessingError):
            await provider.transcribe_audio(np.full(4000, 0.1, dtype=np.float32))


class TestGeminiProviderAndFactory:
    """Test Gemini adapter and provider factory selection."""

    async def test_gemini_provider_parses_multilingual_json(self) -> None:
        class FakeModels:
            async def generate_content(self, **kwargs: Any) -> Any:
                return SimpleNamespace(
                    text='{"text": "आज meeting 5 बजे है", "primary_language": "mixed", '
                    '"detected_languages": ["hi", "en"]}'
                )

        fake_client = SimpleNamespace(aio=SimpleNamespace(models=FakeModels()))
        settings = _make_settings(STT_PROVIDER="gemini", GEMINI_API_KEY="fake-key")
        provider = GeminiLiveProvider(settings, client=fake_client)

        result = await provider.transcribe_audio(np.full(8000, 0.1, dtype=np.float32))
        assert result.text == "आज meeting 5 बजे है"
        assert result.language == "mixed"
        assert result.detected_languages == ["hi", "en"]
        assert result.provider == "gemini"

    async def test_gemini_warmup_raises_when_key_missing(self) -> None:
        settings = _make_settings(STT_PROVIDER="faster_whisper", GEMINI_API_KEY="")
        provider = GeminiLiveProvider(settings)
        with pytest.raises(STTUnavailableError):
            await provider.warmup()

    def test_factory_selects_configured_provider(self) -> None:
        fw = create_stt_provider(_make_settings(STT_PROVIDER="faster_whisper"))
        assert fw.provider_name == "faster_whisper"

        gm = create_stt_provider(_make_settings(STT_PROVIDER="gemini", GEMINI_API_KEY="key"))
        assert gm.provider_name == "gemini"
