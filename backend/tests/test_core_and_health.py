"""Tests for core configuration, logging, middleware, error handling, and health probes."""

import json
import logging
from typing import Any

import pytest
from app.core.config import Settings
from app.core.exceptions import (
    PayloadTooLargeError,
    ResourceNotFoundError,
    STTProcessingError,
)
from app.core.logging import JsonLogFormatter, request_id_ctx
from app.main import create_app
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field, ValidationError


def _make_test_settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "APP_ENV": "test",
        "DEBUG": False,
        "LOG_LEVEL": "WARNING",
        "LOG_FORMAT": "console",
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
    }
    defaults.update(overrides)
    return Settings.model_validate(defaults)


class TestSettingsValidation:
    """Validate configuration parsing and cross-field constraints."""

    def test_constructs_postgres_dsn_when_database_url_omitted(self) -> None:
        settings = Settings.model_validate(
            {
                "POSTGRES_USER": "alice",
                "POSTGRES_PASSWORD": "secret",
                "POSTGRES_HOST": "db.internal",
                "POSTGRES_PORT": 5433,
                "POSTGRES_DB": "stt_db",
                "DATABASE_URL": None,
            }
        )
        assert settings.DATABASE_URL == "postgresql+asyncpg://alice:secret@db.internal:5433/stt_db"

    def test_parses_comma_separated_cors_origins(self) -> None:
        settings = _make_test_settings(CORS_ORIGINS="https://a.example.com, https://b.example.com")
        assert settings.CORS_ORIGINS == ["https://a.example.com", "https://b.example.com"]

    def test_rejects_invalid_api_prefix(self) -> None:
        with pytest.raises(ValidationError):
            _make_test_settings(API_V1_PREFIX="api/v1")

    def test_rejects_non_async_database_url(self) -> None:
        with pytest.raises(ValidationError):
            _make_test_settings(DATABASE_URL="postgresql://user:pass@localhost:5432/db")

    def test_requires_gemini_key_when_gemini_provider_selected(self) -> None:
        with pytest.raises(ValidationError):
            _make_test_settings(STT_PROVIDER="gemini", GEMINI_API_KEY="   ")

    def test_whisper_language_arg_handles_auto_and_empty(self) -> None:
        assert _make_test_settings(WHISPER_DEFAULT_LANGUAGE="").whisper_language_arg is None
        assert _make_test_settings(WHISPER_DEFAULT_LANGUAGE="auto").whisper_language_arg is None
        assert _make_test_settings(WHISPER_DEFAULT_LANGUAGE="hi").whisper_language_arg == "hi"


class TestHealthAndMiddleware:
    """Verify health endpoints, security headers, and request correlation IDs."""

    def test_health_endpoint_returns_ok_and_security_headers(self) -> None:
        app = create_app(_make_test_settings())
        with TestClient(app) as client:
            response = client.get("/api/v1/health", headers={"X-Request-ID": "trace-123"})

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["environment"] == "test"
        assert response.headers["X-Request-ID"] == "trace-123"
        assert "X-Process-Time-Ms" in response.headers
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"

    def test_invalid_incoming_request_id_is_replaced(self) -> None:
        app = create_app(_make_test_settings())
        with TestClient(app) as client:
            response = client.get("/api/v1/health", headers={"X-Request-ID": "bad id!@#"})

        assert response.status_code == 200
        generated_id = response.headers["X-Request-ID"]
        assert generated_id != "bad id!@#"
        assert len(generated_id) == 32

    def test_readiness_endpoint_reports_components(self) -> None:
        app = create_app(_make_test_settings())
        with TestClient(app) as client:
            response = client.get("/api/v1/ready")

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ready"
        assert body["stt_provider"] == "faster_whisper"
        assert body["components"]["configuration"]["status"] == "up"
        assert body["components"]["database"]["status"] == "up"
        assert body["components"]["stt_engine"]["status"] == "up"


class TestGlobalExceptionHandlers:
    """Verify uniform error envelope for domain, validation, HTTP, and unexpected errors."""

    def _build_error_test_app(self) -> TestClient:
        app = create_app(_make_test_settings())
        test_router = APIRouter(prefix="/test-errors")

        class SamplePayload(BaseModel):
            title: str = Field(min_length=3)

        @test_router.post("/validate")
        async def validate_endpoint(payload: SamplePayload) -> dict[str, str]:
            return {"title": payload.title}

        @test_router.get("/not-found")
        async def not_found_endpoint() -> None:
            raise ResourceNotFoundError("Transcription", "abc-123")

        @test_router.get("/stt-fail")
        async def stt_fail_endpoint() -> None:
            raise STTProcessingError("Whisper inference timed out")

        @test_router.get("/too-large")
        async def too_large_endpoint() -> None:
            raise PayloadTooLargeError("Audio chunk exceeds 256 KB")

        @test_router.get("/crash")
        async def crash_endpoint() -> None:
            raise RuntimeError("sensitive internal secret path /etc/passwd")

        app.include_router(test_router)
        return TestClient(app, raise_server_exceptions=False)

    def test_app_exception_not_found_envelope(self) -> None:
        with self._build_error_test_app() as client:
            res = client.get("/test-errors/not-found", headers={"X-Request-ID": "req-404"})

        assert res.status_code == 404
        err = res.json()["error"]
        assert err["code"] == "RESOURCE_NOT_FOUND"
        assert "abc-123" in err["message"]
        assert err["request_id"] == "req-404"

    def test_app_exception_stt_and_payload_errors(self) -> None:
        with self._build_error_test_app() as client:
            stt_res = client.get("/test-errors/stt-fail")
            large_res = client.get("/test-errors/too-large")

        assert stt_res.status_code == 502
        assert stt_res.json()["error"]["code"] == "STT_PROCESSING_ERROR"
        assert large_res.status_code == 413
        assert large_res.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

    def test_request_validation_error_is_normalized(self) -> None:
        with self._build_error_test_app() as client:
            res = client.post("/test-errors/validate", json={"title": "ab"})

        assert res.status_code == 422
        err = res.json()["error"]
        assert err["code"] == "VALIDATION_ERROR"
        assert err["details"][0]["field"] == "body.title"

    def test_unknown_route_returns_standardized_404(self) -> None:
        with self._build_error_test_app() as client:
            res = client.get("/api/v1/does-not-exist")

        assert res.status_code == 404
        err = res.json()["error"]
        assert err["code"] == "NOT_FOUND"
        assert res.headers["X-Request-ID"] == err["request_id"]

    def test_unhandled_exception_does_not_leak_internal_details(self) -> None:
        with self._build_error_test_app() as client:
            res = client.get("/test-errors/crash", headers={"X-Request-ID": "req-500"})

        assert res.status_code == 500
        err = res.json()["error"]
        assert err["code"] == "INTERNAL_SERVER_ERROR"
        assert err["request_id"] == "req-500"
        assert res.headers["X-Request-ID"] == "req-500"
        assert "sensitive internal secret" not in err["message"]


def test_json_log_formatter_includes_request_id() -> None:
    formatter = JsonLogFormatter()
    token = request_id_ctx.set("ctx-999")
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="hello %s",
            args=("world",),
            exc_info=None,
        )
        record.request_id = request_id_ctx.get()
        parsed = json.loads(formatter.format(record))
        assert parsed["request_id"] == "ctx-999"
        assert parsed["message"] == "hello world"
        assert parsed["level"] == "INFO"
    finally:
        request_id_ctx.reset(token)
