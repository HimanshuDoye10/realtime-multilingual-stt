"""Version 1 API router aggregating endpoint modules."""

from fastapi import APIRouter

from app.api.v1.endpoints import health, transcriptions, ws_transcribe

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(transcriptions.router)
api_v1_router.include_router(ws_transcribe.router)
