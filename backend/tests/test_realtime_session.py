"""Streaming behaviour of RealtimeTranscriptionSession under slow (CPU-bound) inference."""

import asyncio
from typing import Any

import numpy as np
from app.core.config import Settings
from app.services.realtime_session import RealtimeTranscriptionSession
from app.services.stt.base import STTProvider, STTResult, STTSegment

SAMPLE_RATE = 16000
CHUNK_SECONDS = 0.25


def _word_level(word_index: int) -> float:
    # Each spoken "word" lasts exactly one second at its own constant amplitude.
    return 0.1 + 0.01 * word_index


def _word_chunk(word_index: int) -> bytes:
    samples = np.full(int(SAMPLE_RATE * CHUNK_SECONDS), _word_level(word_index), dtype=np.float32)
    return (samples * 32767.0).astype("<i2").tobytes()


def _silence_chunk() -> bytes:
    return np.zeros(int(SAMPLE_RATE * CHUNK_SECONDS), dtype="<i2").tobytes()


class SlowMarkerProvider(STTProvider):
    """Fake STT that 'hears' one word per constant-amplitude run of audio.

    Inference is slow: a partial pass only finishes after `delay_chunks` more audio
    chunks have been ingested, mimicking CPU Whisper that is slower than real time.
    A word still being spoken at the end of a partial window is not reported yet.
    """

    def __init__(self, delay_chunks: int) -> None:
        self.delay_chunks = delay_chunks
        self.ingested_chunks = 0
        self.feeding_done = False

    @property
    def provider_name(self) -> str:
        return "slow_marker"

    async def warmup(self) -> None:
        return None

    def is_ready(self) -> tuple[bool, str | None]:
        return True, None

    async def transcribe_audio(
        self,
        audio: np.ndarray,
        *,
        sample_rate: int = 16000,
        language: str | None = None,
        prompt: str | None = None,
        is_final: bool = False,
    ) -> STTResult:
        started_at = self.ingested_chunks
        while (
            not is_final
            and not self.feeding_done
            and self.ingested_chunks < started_at + self.delay_chunks
        ):
            await asyncio.sleep(0)

        segments: list[STTSegment] = []
        codes = np.rint((audio - 0.1) / 0.01).astype(int)
        speech = audio > 0.05
        idx = 0
        while idx < audio.size:
            if not speech[idx]:
                idx += 1
                continue
            end = idx
            while end < audio.size and speech[end] and codes[end] == codes[idx]:
                end += 1
            run_complete = (end - idx) >= sample_rate or end < audio.size
            if run_complete or is_final:
                segments.append(
                    STTSegment(
                        start=idx / sample_rate,
                        end=end / sample_rate,
                        text=f"w{codes[idx]}",
                        language="en",
                        confidence=0.9,
                    )
                )
            idx = end

        return STTResult(
            text=" ".join(seg.text for seg in segments),
            language="en" if segments else None,
            language_probability=0.9,
            detected_languages=["en"] if segments else [],
            segments=segments,
            provider=self.provider_name,
            is_final=is_final,
        )


def _settings(**overrides: Any) -> Settings:
    data: dict[str, Any] = {
        "APP_ENV": "test",
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
        "MIN_AUDIO_WINDOW_SECONDS": 1.0,
        "TRANSCRIPTION_INTERVAL_SECONDS": 1.0,
        "SILENCE_RMS_THRESHOLD": 0.008,
        "MAX_SESSION_DURATION_SECONDS": 600,
    }
    data.update(overrides)
    return Settings.model_validate(data)


async def _stream(
    session: RealtimeTranscriptionSession,
    provider: SlowMarkerProvider,
    chunks: list[bytes],
) -> list[dict[str, object]]:
    """Feed chunks the way the WebSocket endpoint does: ingest inline, infer in a worker."""
    events: list[dict[str, object]] = []
    infer_event = asyncio.Event()
    stop = False

    async def worker() -> None:
        while not stop:
            await infer_event.wait()
            infer_event.clear()
            if stop:
                break
            snapshot = await session.run_pending_transcription()
            if snapshot is not None:
                events.append(snapshot)

    task = asyncio.create_task(worker())
    for chunk in chunks:
        snapshot, should_infer = session.ingest_audio_chunk(chunk)
        provider.ingested_chunks += 1
        if snapshot is not None:
            events.append(snapshot)
        if should_infer:
            infer_event.set()
        for _ in range(3):
            await asyncio.sleep(0)

    provider.feeding_done = True
    stop = True
    infer_event.set()
    await task
    return events


class TestRealtimeSessionStreaming:
    async def test_long_continuous_speech_loses_no_words_with_slow_inference(self) -> None:
        provider = SlowMarkerProvider(delay_chunks=8)  # each pass takes ~2s of audio time
        session = RealtimeTranscriptionSession(settings=_settings(), stt_provider=provider)

        words = 30
        chunks = [_word_chunk(k) for k in range(words) for _ in range(4)]
        await _stream(session, provider, chunks)
        outcome = await session.finalize()

        assert outcome.full_text.split() == [f"w{k}" for k in range(words)]

    async def test_completed_sentences_commit_while_inference_is_always_busy(self) -> None:
        provider = SlowMarkerProvider(delay_chunks=8)
        session = RealtimeTranscriptionSession(settings=_settings(), stt_provider=provider)

        chunks = [_word_chunk(k) for k in range(12) for _ in range(4)]
        events = await _stream(session, provider, chunks)

        committed = [str(evt["committed_text"]) for evt in events if evt["committed_text"]]
        assert committed, "finished segments should be committed during continuous speech"
        # The live window must stay short so each Whisper pass stays fast.
        assert session._buffer.window_duration_seconds < 6.0

    async def test_single_segment_speech_keeps_live_window_short(self) -> None:
        """Hindi output often comes back as one long segment; the window must still cap."""

        class OneSegmentProvider(SlowMarkerProvider):
            async def transcribe_audio(self, audio: np.ndarray, **kwargs: Any) -> STTResult:
                result = await super().transcribe_audio(audio, **kwargs)
                if not result.segments:
                    return result
                merged = STTSegment(
                    start=result.segments[0].start,
                    end=result.segments[-1].end,
                    text=result.text,
                    language="hi",
                    confidence=0.9,
                )
                return STTResult(
                    text=result.text, language="hi", language_probability=0.9,
                    detected_languages=["hi"], segments=[merged],
                    provider=self.provider_name, is_final=result.is_final,
                )

        provider = OneSegmentProvider(delay_chunks=4)
        session = RealtimeTranscriptionSession(settings=_settings(), stt_provider=provider)

        max_window = 0.0
        original = provider.transcribe_audio

        async def tracking(audio: np.ndarray, **kwargs: Any) -> STTResult:
            nonlocal max_window
            max_window = max(max_window, audio.size / SAMPLE_RATE)
            return await original(audio, **kwargs)

        provider.transcribe_audio = tracking  # type: ignore[method-assign]

        chunks = [_word_chunk(k) for k in range(20) for _ in range(4)]
        await _stream(session, provider, chunks)
        outcome = await session.finalize()

        assert outcome.full_text.split() == [f"w{k}" for k in range(20)]
        # Each pass decodes at most ~6s (+ audio that arrived during the previous pass).
        assert max_window <= 8.0

    async def test_speech_right_before_pause_is_transcribed_before_commit(self) -> None:
        provider = SlowMarkerProvider(delay_chunks=2)
        session = RealtimeTranscriptionSession(settings=_settings(), stt_provider=provider)

        chunks = [_word_chunk(k) for k in range(3) for _ in range(4)]
        chunks += [_silence_chunk() for _ in range(8)]  # 2s pause
        chunks += [_word_chunk(5) for _ in range(4)]
        chunks += [_silence_chunk() for _ in range(8)]
        await _stream(session, provider, chunks)
        outcome = await session.finalize()

        assert outcome.full_text.split() == ["w0", "w1", "w2", "w5"]

    async def test_finalize_skips_extra_pass_when_nothing_new_was_spoken(self) -> None:
        provider = SlowMarkerProvider(delay_chunks=0)
        session = RealtimeTranscriptionSession(settings=_settings(), stt_provider=provider)

        calls = 0
        original = provider.transcribe_audio

        async def counting(audio: np.ndarray, **kwargs: Any) -> STTResult:
            nonlocal calls
            calls += 1
            return await original(audio, **kwargs)

        provider.transcribe_audio = counting  # type: ignore[method-assign]

        chunks = [_word_chunk(1) for _ in range(4)] + [_silence_chunk() for _ in range(2)]
        await _stream(session, provider, chunks)
        calls_before_stop = calls
        outcome = await session.finalize()

        assert outcome.full_text == "w1"
        assert calls == calls_before_stop
