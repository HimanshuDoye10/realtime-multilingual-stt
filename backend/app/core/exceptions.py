"""Domain exception hierarchy and global FastAPI exception handlers."""

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_ctx

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base application exception carrying HTTP status, error code, and details."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
        code: str = "INTERNAL_ERROR",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details or []


class ValidationFailedError(AppError):
    """Raised when domain or audio payload validation fails."""

    def __init__(
        self,
        message: str = "Request validation failed.",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="VALIDATION_ERROR",
            details=details,
        )


class ResourceNotFoundError(AppError):
    """Raised when a requested entity does not exist."""

    def __init__(self, resource: str, identifier: Any) -> None:
        super().__init__(
            f"{resource} with id '{identifier}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            code="RESOURCE_NOT_FOUND",
            details=[{"resource": resource, "id": str(identifier)}],
        )


class ConflictError(AppError):
    """Raised when an operation conflicts with existing resource state."""

    def __init__(
        self,
        message: str = "Resource conflict occurred.",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_409_CONFLICT,
            code="CONFLICT",
            details=details,
        )


class PayloadTooLargeError(AppError):
    """Raised when an audio frame or request payload exceeds configured bounds."""

    def __init__(self, message: str = "Payload exceeds maximum allowed size.") -> None:
        super().__init__(
            message,
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            code="PAYLOAD_TOO_LARGE",
        )


class STTProcessingError(AppError):
    """Raised when speech-to-text inference fails."""

    def __init__(
        self,
        message: str = "Speech-to-text processing failed.",
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="STT_PROCESSING_ERROR",
            details=details,
        )


class STTUnavailableError(AppError):
    """Raised when the configured STT provider is unavailable or uninitialized."""

    def __init__(self, message: str = "Speech-to-text service is currently unavailable.") -> None:
        super().__init__(
            message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="STT_UNAVAILABLE",
        )


class DatabaseOperationError(AppError):
    """Raised when a database query or transaction fails unexpectedly."""

    def __init__(
        self, message: str = "A database error occurred while processing the request."
    ) -> None:
        super().__init__(
            message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="DATABASE_ERROR",
        )


class ConfigurationError(AppError):
    """Raised when server configuration is invalid or incomplete."""

    def __init__(self, message: str = "Server configuration is invalid.") -> None:
        super().__init__(
            message,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="CONFIGURATION_ERROR",
        )


def build_error_response(
    *,
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    """Build a uniform JSON error envelope with request correlation metadata."""
    request_id = getattr(request.state, "request_id", None) or request_id_ctx.get()
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or [],
                "request_id": request_id,
                "timestamp": datetime.now(UTC).isoformat(),
            }
        },
    )


def _http_status_to_code(status_code: int) -> str:
    mapping = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        413: "PAYLOAD_TOO_LARGE",
        422: "VALIDATION_ERROR",
        429: "TOO_MANY_REQUESTS",
    }
    return mapping.get(status_code, f"HTTP_{status_code}")


def register_exception_handlers(app: FastAPI) -> None:
    """Attach centralized exception handlers to the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        if exc.status_code >= 500:
            logger.error(
                "Application error [%s]: %s",
                exc.code,
                exc.message,
                extra={"error_code": exc.code, "path": request.url.path},
            )
        else:
            logger.warning(
                "Client error [%s]: %s",
                exc.code,
                exc.message,
                extra={"error_code": exc.code, "path": request.url.path},
            )
        return build_error_response(
            request=request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        normalized_details: list[dict[str, Any]] = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", []))
            normalized_details.append(
                {
                    "field": loc or "request",
                    "message": str(err.get("msg", "Invalid value")),
                    "type": str(err.get("type", "value_error")),
                }
            )
        logger.warning(
            "Validation error on %s (%d issues)",
            request.url.path,
            len(normalized_details),
            extra={"error_code": "VALIDATION_ERROR", "path": request.url.path},
        )
        return build_error_response(
            request=request,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="VALIDATION_ERROR",
            message="One or more request fields failed validation.",
            details=normalized_details,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = _http_status_to_code(exc.status_code)
        detail = exc.detail if isinstance(exc.detail, str) else "HTTP request error."
        logger.warning(
            "HTTP %d [%s] on %s: %s",
            exc.status_code,
            code,
            request.url.path,
            detail,
            extra={"error_code": code, "path": request.url.path},
        )
        return build_error_response(
            request=request,
            status_code=exc.status_code,
            code=code,
            message=detail,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_exception(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None) or request_id_ctx.get()
        token = request_id_ctx.set(request_id)
        try:
            logger.exception(
                "Unhandled internal error on %s %s: %s",
                request.method,
                request.url.path,
                exc,
                extra={"error_code": "INTERNAL_SERVER_ERROR", "path": request.url.path},
            )
        finally:
            request_id_ctx.reset(token)

        response = build_error_response(
            request=request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred. Please try again later.",
        )
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response
