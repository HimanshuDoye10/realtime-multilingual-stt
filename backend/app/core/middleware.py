"""ASGI middleware for correlation IDs, latency metrics, CORS, and security headers."""

import logging
import re
import time
import uuid

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.logging import request_id_ctx

logger = logging.getLogger(__name__)
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _extract_or_generate_request_id(headers: Headers) -> str:
    incoming = headers.get("x-request-id", "").strip()
    if incoming and REQUEST_ID_PATTERN.match(incoming):
        return incoming
    return uuid.uuid4().hex


class RequestContextMiddleware:
    """Pure ASGI middleware attaching correlation IDs, security headers, and access logs."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        request_id = _extract_or_generate_request_id(headers)
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_ctx.set(request_id)

        if scope["type"] == "websocket":
            try:
                await self.app(scope, receive, send)
            finally:
                request_id_ctx.reset(token)
            return

        start_time = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
                mutable_headers = MutableHeaders(scope=message)
                mutable_headers["X-Request-ID"] = request_id
                mutable_headers["X-Process-Time-Ms"] = str(duration_ms)
                mutable_headers["X-Content-Type-Options"] = "nosniff"
                mutable_headers["X-Frame-Options"] = "DENY"
                mutable_headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            logger.info(
                "%s %s -> %d (%.2f ms)",
                scope.get("method", "HTTP"),
                scope.get("path", "/"),
                status_code,
                duration_ms,
                extra={
                    "method": scope.get("method", "HTTP"),
                    "path": scope.get("path", "/"),
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )
            request_id_ctx.reset(token)


def configure_middleware(app: FastAPI, settings: Settings) -> None:
    """Register CORS and request-context middleware on the FastAPI instance."""
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-Process-Time-Ms"],
    )
    # Added after CORS so it wraps outermost and sets request_id before inner handlers.
    app.add_middleware(RequestContextMiddleware)
