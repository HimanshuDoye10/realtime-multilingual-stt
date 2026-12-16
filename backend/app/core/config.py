"""Application configuration loaded and validated from environment variables."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Validated runtime settings for the Real-Time Multilingual STT backend."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE) if DEFAULT_ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Application
    APP_NAME: str = Field(default="Real-Time Multilingual STT", min_length=2, max_length=100)
    APP_VERSION: str = Field(default="0.1.0", min_length=1, max_length=32)
    APP_ENV: Literal["development", "staging", "production", "test"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    LOG_FORMAT: Literal["console", "json"] = "console"

    # Security / CORS
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
        ]
    )

    # Database
    POSTGRES_USER: str = Field(default="stt_user", min_length=1)
    POSTGRES_PASSWORD: str = Field(default="stt_dev_password", min_length=1)
    POSTGRES_DB: str = Field(default="realtime_stt", min_length=1)
    POSTGRES_HOST: str = Field(default="localhost", min_length=1)
    POSTGRES_PORT: int = Field(default=5432, ge=1, le=65535)
    DATABASE_URL: str | None = None
    DB_POOL_SIZE: int = Field(default=10, ge=1, le=100)
    DB_MAX_OVERFLOW: int = Field(default=20, ge=0, le=100)
    DB_ECHO: bool = False

    # Speech-to-Text Provider
    STT_PROVIDER: Literal["faster_whisper", "gemini"] = "faster_whisper"
    WHISPER_MODEL_SIZE: Literal["tiny", "base", "small", "medium", "large-v3"] = "small"
    WHISPER_DEVICE: Literal["cpu", "cuda", "auto"] = "cpu"
    WHISPER_COMPUTE_TYPE: Literal["int8", "float16", "float32", "default"] = "int8"
    WHISPER_DOWNLOAD_ROOT: str = "./models_cache"
    WHISPER_DEFAULT_LANGUAGE: str = ""
    WHISPER_BEAM_SIZE: int = Field(default=2, ge=1, le=10)
    WHISPER_VAD_FILTER: bool = True
    WHISPER_MULTILINGUAL: bool = True
    STT_PRELOAD_ON_STARTUP: bool = False

    GEMINI_API_KEY: str = ""
    GEMINI_LIVE_MODEL: str = "gemini-2.0-flash-live-001"

    # Audio Streaming & Validation Guardrails
    AUDIO_SAMPLE_RATE: int = Field(default=16000, ge=8000, le=48000)
    MAX_AUDIO_CHUNK_BYTES: int = Field(default=262144, ge=1024, le=5_242_880)
    MAX_SESSION_DURATION_SECONDS: int = Field(default=600, ge=10, le=7200)
    MIN_AUDIO_WINDOW_SECONDS: float = Field(default=1.0, ge=0.25, le=10.0)
    TRANSCRIPTION_INTERVAL_SECONDS: float = Field(default=1.5, ge=0.5, le=15.0)
    SILENCE_RMS_THRESHOLD: float = Field(default=0.008, ge=0.0, le=0.5)

    @field_validator("API_V1_PREFIX")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned.startswith("/"):
            raise ValueError("API_V1_PREFIX must start with '/'")
        if len(cleaned) > 1 and cleaned.endswith("/"):
            cleaned = cleaned.rstrip("/")
        return cleaned

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON must be a list of origin strings")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        raise ValueError("CORS_ORIGINS must be a list or comma/JSON string")

    @model_validator(mode="after")
    def validate_cross_field_settings(self) -> "Settings":
        if not self.DATABASE_URL:
            self.DATABASE_URL = (
                f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
                f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
            )
        else:
            allowed_prefixes = ("postgresql+asyncpg://", "sqlite+aiosqlite://")
            if not self.DATABASE_URL.startswith(allowed_prefixes):
                raise ValueError(
                    "DATABASE_URL must use an async driver prefix: "
                    f"{', '.join(allowed_prefixes)}"
                )

        if self.STT_PROVIDER == "gemini" and not self.GEMINI_API_KEY.strip():
            raise ValueError("GEMINI_API_KEY is required when STT_PROVIDER is set to 'gemini'")

        return self

    @property
    def is_production(self) -> bool:
        """Return True when running in production mode."""
        return self.APP_ENV == "production"

    @property
    def whisper_language_arg(self) -> str | None:
        """Return Whisper language code or None for automatic multilingual detection."""
        cleaned = self.WHISPER_DEFAULT_LANGUAGE.strip().lower()
        if not cleaned or cleaned == "auto":
            return None
        return cleaned


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance for dependency injection."""
    return Settings()
