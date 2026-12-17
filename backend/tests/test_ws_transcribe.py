"""Integration tests for real-time WebSocket transcription and auto-persistence."""

from pathlib import Path
from typing import Any

import numpy as np
from app.core.config import Settings
from app.db.session import DatabaseManager
from app.main import create_app
from app.models import Base
from app.services.audio_processor import float32_to_wav_bytes
from app.services.stt.base import STTProvider, STTResult, STTSegment
from fastapi.testclient import TestClient


class MockMultilingualSTTProvider(STTProvider):
    """Deterministic fake STT provider simulating Hindi + English transcription."""

    def __init__(self, *, fail_with: Exception | None = None) -> None:
        self.calls: int = 0
        self.fail_with = fail_with

    @property
    def provider_name(self) -> str:
        return "mock_whisper"

    async def warmup(self) -> None:
        return None

    def is_ready(self) -> tuple[bool, str | None]:
        return True, "mock ready"

    async def transcribe_audio(
        self,
        audio: np.ndarray,
        *,
        sample_rate: int = 16000,
        language: str | None = None,
        prompt: str | None = None,
        is_final: bool = False,
    ) -> STTResult:
        if self.fail_with is not None:
            raise self.fail_with

        self.calls += 1
        duration = round(audio.size / float(sample_rate), 3)
        if self.calls == 1:
            return STTResult(
                text="नमस्ते team, आज हम live transcription test कर रहे हैं",
                language="mixed",
                language_probability=0.92,
                detected_languages=["hi", "en"],
                segments=[
                    STTSegment(
                        start=0.0,
                        end=min(duration, 1.0),
                        text="नमस्ते team,",
                        language="hi",
                        confidence=0.93,
                    ),
                    STTSegment(
                        start=min(duration, 1.0),
                        end=duration,
                        text="आज हम live transcription test कर रहे हैं",
                        language="en",
                        confidence=0.90,
                    ),
                ],
                provider=self.provider_name,
                is_final=is_final,
            )

        return STTResult(
            text="second sentence works smoothly",
            language="en",
            language_probability=0.95,
            detected_languages=["en"],
            segments=[
                STTSegment(
                    start=0.0,
                    end=duration,
                    text="second sentence works smoothly",
                    language="en",
                    confidence=0.95,
                )
            ],
            provider=self.provider_name,
            is_final=is_final,
        )


def _pcm16_speech(seconds: float, sample_rate: int = 16000, amplitude: float = 0.2) -> bytes:
    num_samples = int(seconds * sample_rate)
    t = np.linspace(0, seconds, num_samples, endpoint=False, dtype=np.float32)
    wave = (amplitude * np.sin(2 * np.pi * 300.0 * t)).astype(np.float32)
    return bytes((wave * 32767.0).astype("<i2").tobytes())


def _pcm16_silence(seconds: float, sample_rate: int = 16000) -> bytes:
    num_samples = int(seconds * sample_rate)
    return np.zeros(num_samples, dtype="<i2").tobytes()


def _build_ws_test_app(
    tmp_path: Path,
    stt_provider: STTProvider,
    **setting_overrides: Any,
) -> tuple[Any, DatabaseManager]:
    db_file = tmp_path / "ws_test.db"
    cfg: dict[str, Any] = {
        "APP_ENV": "test",
        "DEBUG": False,
        "LOG_LEVEL": "WARNING",
        "DATABASE_URL": f"sqlite+aiosqlite:///{db_file.as_posix()}",
        "MIN_AUDIO_WINDOW_SECONDS": 0.5,
        "TRANSCRIPTION_INTERVAL_SECONDS": 0.5,
        "SILENCE_RMS_THRESHOLD": 0.01,
        "MAX_AUDIO_CHUNK_BYTES": 131072,
        "MAX_SESSION_DURATION_SECONDS": 30,
    }
    cfg.update(setting_overrides)
    settings = Settings.model_validate(cfg)
    app = create_app(settings)
    db_manager = DatabaseManager(settings)
    return app, db_manager


async def _init_schema(db_manager: DatabaseManager) -> None:
    async with db_manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


class TestWebSocketTranscribe:
    """Verify WebSocket streaming, validation, pause commits, and DB auto-save."""

    async def test_streaming_session_emits_partials_commits_and_saves_to_db(
        self, tmp_path: Path
    ) -> None:
        provider = MockMultilingualSTTProvider()
        app, db_manager = _build_ws_test_app(tmp_path, provider)
        await _init_schema(db_manager)

        with TestClient(app) as client:
            app.state.db = db_manager
            app.state.stt_provider = provider

            with client.websocket_connect("/api/v1/ws/transcribe") as ws:
                started = ws.receive_json()
                assert started["type"] == "session_started"
                assert started["provider"] == "mock_whisper"

                ws.send_json({"type": "ping"})
                pong = ws.receive_json()
                assert pong["type"] == "pong"

                ws.send_json(
                    {
                        "type": "start",
                        "title": "Live Hinglish Demo",
                        "language": "auto",
                        "audio_format": "pcm_s16le",
                        "sample_rate": 16000,
                        "auto_save": True,
                    }
                )
                reconfigured = ws.receive_json()
                assert reconfigured["type"] == "session_started"

                # First spoken sentence -> triggers partial transcript
                ws.send_bytes(_pcm16_speech(0.8))
                partial1 = ws.receive_json()
                assert partial1["type"] == "partial"
                assert "नमस्ते team" in partial1["full_text"]
                # Finished segments commit immediately; only the open phrase stays interim.
                assert "नमस्ते team" in partial1["committed_text"]
                assert "live transcription" in partial1["interim_text"]
                assert partial1["detected_languages"] == ["hi", "en"]

                # Silence pause >= 1.2s commits first sentence into committed_text
                ws.send_bytes(_pcm16_silence(1.3))
                committed_evt = ws.receive_json()
                assert committed_evt["type"] == "partial"
                assert "नमस्ते team" in committed_evt["committed_text"]
                assert committed_evt["interim_text"] == ""

                # Second spoken sentence -> finalized on stop
                ws.send_bytes(_pcm16_speech(0.6))
                partial2 = ws.receive_json()
                assert partial2["type"] == "partial"
                assert "second sentence" in partial2["full_text"]

                ws.send_json({"type": "stop", "save": True})
                final_evt = ws.receive_json()
                assert final_evt["type"] == "final"
                assert "नमस्ते team" in final_evt["full_text"]
                assert "second sentence works smoothly" in final_evt["full_text"]
                assert final_evt["primary_language"] == "mixed"

                saved_evt = ws.receive_json()
                assert saved_evt["type"] == "saved"
                saved_id = saved_evt["transcription"]["id"]
                assert saved_evt["transcription"]["title"] == "Live Hinglish Demo"

            # Verify persisted record via REST GET
            rest_res = client.get(f"/api/v1/transcriptions/{saved_id}")
            assert rest_res.status_code == 200
            assert rest_res.json()["word_count"] >= 10

        await db_manager.close()

    async def test_encoded_wav_streaming_and_auto_save_false(self, tmp_path: Path) -> None:
        provider = MockMultilingualSTTProvider()
        app, db_manager = _build_ws_test_app(tmp_path, provider)
        await _init_schema(db_manager)

        t = np.linspace(0, 0.7, 11200, endpoint=False, dtype=np.float32)
        wav_bytes = float32_to_wav_bytes(
            (0.25 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32),
            sample_rate=16000,
        )

        with TestClient(app) as client:
            app.state.db = db_manager
            app.state.stt_provider = provider

            with client.websocket_connect("/api/v1/ws/transcribe") as ws:
                ws.receive_json()
                ws.send_json(
                    {
                        "type": "start",
                        "audio_format": "encoded",
                        "auto_save": False,
                    }
                )
                ws.receive_json()

                ws.send_bytes(wav_bytes)
                partial = ws.receive_json()
                assert partial["type"] == "partial"

                ws.send_json({"type": "stop"})
                final_evt = ws.receive_json()
                assert final_evt["type"] == "final"

            # Confirm nothing was persisted when auto_save=False
            list_res = client.get("/api/v1/transcriptions")
            assert list_res.status_code == 200
            assert list_res.json()["pagination"]["total"] == 0

        await db_manager.close()

    async def test_handles_bad_control_frames_and_oversized_audio_gracefully(
        self, tmp_path: Path
    ) -> None:
        provider = MockMultilingualSTTProvider()
        app, db_manager = _build_ws_test_app(
            tmp_path,
            provider,
            MAX_AUDIO_CHUNK_BYTES=4096,
        )
        await _init_schema(db_manager)

        with TestClient(app) as client:
            app.state.db = db_manager
            app.state.stt_provider = provider

            with client.websocket_connect("/api/v1/ws/transcribe") as ws:
                ws.receive_json()

                ws.send_text("not-json")
                err1 = ws.receive_json()
                assert err1["type"] == "error"
                assert err1["code"] == "VALIDATION_ERROR"
                assert err1["recoverable"] is True

                ws.send_json({"type": "unknown_cmd"})
                err2 = ws.receive_json()
                assert err2["type"] == "error"
                assert err2["recoverable"] is True

                # Oversized binary frame -> recoverable PAYLOAD_TOO_LARGE
                ws.send_bytes(b"\x00" * 8192)
                err3 = ws.receive_json()
                assert err3["type"] == "error"
                assert err3["code"] == "PAYLOAD_TOO_LARGE"
                assert err3["recoverable"] is True

                ws.send_json({"type": "stop", "save": False})
                ws.receive_json()

        await db_manager.close()

    async def test_stt_error_on_stop_emits_structured_error_without_crash(
        self, tmp_path: Path
    ) -> None:
        from app.core.exceptions import STTProcessingError

        provider = MockMultilingualSTTProvider(fail_with=STTProcessingError("Final pass failed"))
        app, db_manager = _build_ws_test_app(
            tmp_path,
            provider,
            MIN_AUDIO_WINDOW_SECONDS=5.0,
            TRANSCRIPTION_INTERVAL_SECONDS=5.0,
        )
        await _init_schema(db_manager)

        with TestClient(app) as client:
            app.state.db = db_manager
            app.state.stt_provider = provider

            with client.websocket_connect("/api/v1/ws/transcribe") as ws:
                ws.receive_json()
                ws.send_bytes(_pcm16_speech(0.8))
                ws.send_json({"type": "stop", "save": True})
                err = ws.receive_json()
                assert err["type"] == "error"
                assert err["code"] == "STT_PROCESSING_ERROR"
                assert err["recoverable"] is False

        await db_manager.close()

    async def test_stt_error_emits_structured_error_without_crash(
        self, tmp_path: Path
    ) -> None:
        from app.core.exceptions import STTProcessingError

        provider = MockMultilingualSTTProvider(fail_with=STTProcessingError("Model crashed"))
        app, db_manager = _build_ws_test_app(tmp_path, provider)
        await _init_schema(db_manager)

        with TestClient(app) as client:
            app.state.db = db_manager
            app.state.stt_provider = provider

            with client.websocket_connect("/api/v1/ws/transcribe") as ws:
                ws.receive_json()
                ws.send_bytes(_pcm16_speech(0.8))
                err = ws.receive_json()
                assert err["type"] == "error"
                assert err["code"] == "STT_PROCESSING_ERROR"
                assert err["recoverable"] is True

        await db_manager.close()
