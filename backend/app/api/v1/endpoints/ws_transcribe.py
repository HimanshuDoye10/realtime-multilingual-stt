"""Real-time WebSocket endpoint for streaming multilingual speech-to-text."""

import asyncio
import json
import logging
from contextlib import suppress
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from starlette.websockets import WebSocketState

from app.core.config import Settings
from app.core.exceptions import AppError, STTUnavailableError
from app.db.session import DatabaseManager
from app.models.transcription import TranscriptionStatus
from app.repositories.transcription_repo import TranscriptionRepository
from app.schemas.transcription import TranscriptionCreate, TranscriptionSegment
from app.schemas.ws import (
    WSErrorEvent,
    WSFinalTranscriptEvent,
    WSPartialTranscriptEvent,
    WSPingMessage,
    WSPongEvent,
    WSSavedEvent,
    WSSessionStartedEvent,
    WSStartMessage,
    WSStopMessage,
)
from app.services.realtime_session import RealtimeTranscriptionSession, SessionOutcome
from app.services.stt.base import STTProvider
from app.services.transcription_service import TranscriptionService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["WebSocket Transcription"])


async def _safe_send_json(websocket: WebSocket, payload: dict[str, Any]) -> None:
    if websocket.client_state == WebSocketState.CONNECTED:
        with suppress(WebSocketDisconnect, RuntimeError):
            await websocket.send_json(payload)


async def _persist_outcome(
    db_manager: DatabaseManager | None,
    session: RealtimeTranscriptionSession,
    outcome: SessionOutcome,
) -> dict[str, Any] | None:
    if db_manager is None or not outcome.full_text.strip():
        return None

    async with db_manager.session_factory() as db_session:
        service = TranscriptionService(TranscriptionRepository(db_session))
        segments = [TranscriptionSegment.model_validate(seg) for seg in outcome.segments]
        created = await service.create_transcription(
            TranscriptionCreate(
                title=session.title,
                full_text=outcome.full_text,
                primary_language=outcome.primary_language,
                detected_languages=outcome.detected_languages,
                segments=segments,
                duration_seconds=outcome.duration_seconds,
                stt_provider=outcome.provider,
                status=TranscriptionStatus.COMPLETED,
            )
        )
        return created.model_dump(mode="json")


def _session_started_payload(session: RealtimeTranscriptionSession) -> dict[str, Any]:
    return WSSessionStartedEvent(
        session_id=session.session_id,
        provider=session.stt_provider.provider_name,
        sample_rate=session.sample_rate,
        audio_format=session.audio_format,
        language=session.language or "auto",
    ).model_dump(mode="json")


@router.websocket("/ws/transcribe")
async def websocket_transcribe(websocket: WebSocket) -> None:
    """Stream live audio frames over WebSocket without blocking ping/receive loops."""
    settings: Settings = websocket.app.state.settings
    stt_provider: STTProvider | None = getattr(websocket.app.state, "stt_provider", None)
    db_manager: DatabaseManager | None = getattr(websocket.app.state, "db", None)

    await websocket.accept()

    if stt_provider is None:
        err = WSErrorEvent(
            session_id="uninitialized",
            code="STT_UNAVAILABLE",
            message="Speech-to-text service is not initialized.",
            recoverable=False,
        )
        await _safe_send_json(websocket, err.model_dump(mode="json"))
        await websocket.close(code=1011)
        return

    session = RealtimeTranscriptionSession(settings=settings, stt_provider=stt_provider)
    await _safe_send_json(websocket, _session_started_payload(session))

    should_save_on_exit = session.auto_save
    finalized = False
    stop_worker = False
    infer_event = asyncio.Event()
    send_lock = asyncio.Lock()

    async def send_event(payload: dict[str, Any]) -> None:
        async with send_lock:
            await _safe_send_json(websocket, payload)

    async def inference_worker() -> None:
        nonlocal finalized
        while not stop_worker:
            await infer_event.wait()
            infer_event.clear()
            if stop_worker:
                break
            try:
                partial_payload = await session.run_pending_transcription()
                if partial_payload is not None:
                    partial_evt = WSPartialTranscriptEvent.model_validate(partial_payload)
                    await send_event(partial_evt.model_dump(mode="json"))
            except STTUnavailableError as exc:
                err = WSErrorEvent(
                    session_id=session.session_id,
                    code=exc.code,
                    message=exc.message,
                    recoverable=False,
                )
                await send_event(err.model_dump(mode="json"))
                finalized = True
                if websocket.client_state == WebSocketState.CONNECTED:
                    await websocket.close(code=1011)
                break
            except AppError as exc:
                err = WSErrorEvent(
                    session_id=session.session_id,
                    code=exc.code,
                    message=exc.message,
                    recoverable=True,
                )
                await send_event(err.model_dump(mode="json"))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception(
                    "Unexpected STT worker error (session=%s): %s",
                    session.session_id,
                    exc,
                )
                err = WSErrorEvent(
                    session_id=session.session_id,
                    code="STT_PROCESSING_ERROR",
                    message="Speech-to-text processing encountered an unexpected error.",
                    recoverable=True,
                )
                await send_event(err.model_dump(mode="json"))

    worker_task = asyncio.create_task(inference_worker())

    try:
        while True:
            message = await websocket.receive()
            msg_type = message.get("type")

            if msg_type == "websocket.disconnect":
                break

            if message.get("text") is not None:
                raw_text = message["text"]
                try:
                    payload = json.loads(raw_text)
                    cmd_type = payload.get("type") if isinstance(payload, dict) else None
                except json.JSONDecodeError:
                    err = WSErrorEvent(
                        session_id=session.session_id,
                        code="VALIDATION_ERROR",
                        message="Control message must be valid JSON.",
                        recoverable=True,
                    )
                    await send_event(err.model_dump(mode="json"))
                    continue

                if cmd_type == "start":
                    try:
                        start_cmd = WSStartMessage.model_validate(payload)
                        session.configure(
                            title=start_cmd.title,
                            language=start_cmd.language,
                            audio_format=start_cmd.audio_format,
                            sample_rate=start_cmd.sample_rate,
                            auto_save=start_cmd.auto_save,
                        )
                        should_save_on_exit = start_cmd.auto_save
                        await send_event(_session_started_payload(session))
                    except ValidationError as exc:
                        err = WSErrorEvent(
                            session_id=session.session_id,
                            code="VALIDATION_ERROR",
                            message=f"Invalid start configuration: {exc.errors()[0]['msg']}",
                            recoverable=True,
                        )
                        await send_event(err.model_dump(mode="json"))
                    continue

                if cmd_type == "ping":
                    try:
                        WSPingMessage.model_validate(payload)
                        await send_event(WSPongEvent().model_dump(mode="json"))
                    except ValidationError:
                        err = WSErrorEvent(
                            session_id=session.session_id,
                            code="VALIDATION_ERROR",
                            message="Invalid ping payload.",
                            recoverable=True,
                        )
                        await send_event(err.model_dump(mode="json"))
                    continue

                if cmd_type == "stop":
                    try:
                        stop_cmd = WSStopMessage.model_validate(payload)
                    except ValidationError:
                        err = WSErrorEvent(
                            session_id=session.session_id,
                            code="VALIDATION_ERROR",
                            message="Invalid stop command payload.",
                            recoverable=True,
                        )
                        await send_event(err.model_dump(mode="json"))
                        continue

                    stop_worker = True
                    infer_event.set()
                    await worker_task

                    save_requested = (
                        stop_cmd.save if stop_cmd.save is not None else session.auto_save
                    )
                    try:
                        outcome = await session.finalize()
                    except AppError as exc:
                        err = WSErrorEvent(
                            session_id=session.session_id,
                            code=exc.code,
                            message=exc.message,
                            recoverable=False,
                        )
                        await send_event(err.model_dump(mode="json"))
                        finalized = True
                        await websocket.close(code=1011)
                        break

                    finalized = True

                    final_evt = WSFinalTranscriptEvent(
                        session_id=session.session_id,
                        full_text=outcome.full_text,
                        primary_language=outcome.primary_language,
                        detected_languages=outcome.detected_languages,
                        segments=outcome.segments,
                        duration_seconds=outcome.duration_seconds,
                    )
                    await send_event(final_evt.model_dump(mode="json"))

                    if save_requested and outcome.full_text.strip():
                        saved = await _persist_outcome(db_manager, session, outcome)
                        if saved is not None:
                            await send_event(
                                {
                                    "type": WSSavedEvent.model_fields["type"].default,
                                    "session_id": session.session_id,
                                    "transcription": saved,
                                }
                            )

                    await websocket.close(code=1000)
                    break

                err = WSErrorEvent(
                    session_id=session.session_id,
                    code="VALIDATION_ERROR",
                    message=f"Unsupported control message type: '{cmd_type}'.",
                    recoverable=True,
                )
                await send_event(err.model_dump(mode="json"))
                continue

            if message.get("bytes") is not None:
                chunk: bytes = message["bytes"]
                try:
                    committed_snapshot, should_infer = session.ingest_audio_chunk(chunk)
                    if committed_snapshot is not None:
                        partial_evt = WSPartialTranscriptEvent.model_validate(committed_snapshot)
                        await send_event(partial_evt.model_dump(mode="json"))
                    if should_infer:
                        infer_event.set()
                except AppError as exc:
                    recoverable = exc.status_code != 413 or (
                        session.total_duration_seconds <= settings.MAX_SESSION_DURATION_SECONDS
                    )
                    err = WSErrorEvent(
                        session_id=session.session_id,
                        code=exc.code,
                        message=exc.message,
                        recoverable=recoverable,
                    )
                    await send_event(err.model_dump(mode="json"))
                    if not recoverable:
                        stop_worker = True
                        infer_event.set()
                        await worker_task
                        outcome = await session.finalize()
                        finalized = True
                        if should_save_on_exit and outcome.full_text.strip():
                            saved = await _persist_outcome(db_manager, session, outcome)
                            if saved is not None:
                                await send_event(
                                    {
                                        "type": "saved",
                                        "session_id": session.session_id,
                                        "transcription": saved,
                                    }
                                )
                        await websocket.close(code=1009)
                        break

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected (session=%s)", session.session_id)
    except Exception as exc:
        logger.exception("Unexpected WebSocket error (session=%s): %s", session.session_id, exc)
        err = WSErrorEvent(
            session_id=session.session_id,
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected streaming error occurred.",
            recoverable=False,
        )
        await send_event(err.model_dump(mode="json"))
        if websocket.client_state == WebSocketState.CONNECTED:
            await websocket.close(code=1011)
    finally:
        stop_worker = True
        if not worker_task.done():
            worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await worker_task

        if not finalized and should_save_on_exit:
            try:
                outcome = await session.finalize()
                if outcome.full_text.strip():
                    await _persist_outcome(db_manager, session, outcome)
            except Exception:
                logger.exception(
                    "Failed to auto-persist session %s on disconnect",
                    session.session_id,
                )
