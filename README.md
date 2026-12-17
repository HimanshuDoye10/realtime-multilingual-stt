# Real-Time Multilingual Speech-to-Text Service

Production-grade web application for **real-time multilingual speech-to-text** (supporting **Hindi, English, and mixed Hindi + English / Hinglish** speech), backed by **PostgreSQL** and a full **CRUD Transcription History Dashboard**.

Built with **FastAPI (WebSockets + REST)**, **SQLAlchemy 2.0 (async) + Alembic**, **self-hosted `faster-whisper`** (with an optional Gemini `gemini-3.5-flash-lite` adapter), and **React + TypeScript + Tailwind CSS**.

---

## Live Deployment

- **Frontend Web App (Vercel):** https://realtime-multilingual-stt.vercel.app/
- **Backend API Docs (Swagger):** https://realtime-multilingual-stt-api-self.vercel.app/docs
- **Readiness Probe:** https://realtime-multilingual-stt-api-self.vercel.app/api/v1/ready
- **Database:** Managed PostgreSQL (Neon) with Alembic migrations

> **Cloud vs. Local STT Provider:** The live Vercel deployment runs `STT_PROVIDER=gemini` (`gemini-3.5-flash-lite`) for fast serverless cold starts and low memory footprint, while local and Docker Compose deployments default to self-hosted open-source **`faster-whisper`** (`small`, `int8`, CPU).

---

## Key Features

- **Real-Time Streaming Transcription (`/api/v1/ws/transcribe`):**
  - Browser microphone capture resampled to 16 kHz mono PCM16 (`pcm_s16le`) and streamed over WebSocket (also supports encoded audio chunks such as WAV/WebM/Opus via `PyAV`).
  - Live `partial` updates separating **committed utterances** from **interim text**, with silence-pause boundary commitment and cumulative segment timestamps.
  - Real-time local RMS audio level meter and connection lifecycle management (`idle`, `connecting`, `recording`, `finalizing`, `error`).
- **Multilingual & Code-Switching Support (Hindi + English):**
  - Self-deployed open-source **`faster-whisper`** running with `task="transcribe"`, `multilingual=True` (segment-level language detection when language mode is `auto`), and Silero VAD hallucination filtering.
  - Preserves Unicode Devanagari (`हिन्दी`) alongside Latin (`English`) script across API payloads, PostgreSQL storage, and UI rendering.
  - Pluggable `STTProvider` strategy layer (`STT_PROVIDER=faster_whisper` default, or `STT_PROVIDER=gemini` with `GEMINI_API_KEY`).
- **Relational Persistence & Full CRUD Dashboard (`/api/v1/transcriptions`):**
  - Create (auto-save from live session or manual entry), Read/Search/Filter/Sort/Paginate, Update (`PATCH`), and Delete (`DELETE`) records stored in PostgreSQL.
  - Full-text search (SQL wildcard-safe `ILIKE`), language filter (`mixed`, `hi`, `en`), status filter, and timed segment viewer.
- **Production Engineering Standards:**
  - Validated `pydantic-settings` configuration with fail-fast startup checks.
  - Pure ASGI correlation middleware (`X-Request-ID`, latency headers, security headers) and structured JSON/console logging.
  - Domain exception hierarchy & unified JSON error envelopes (`code`, `message`, `details`, `request_id`, `timestamp`).
  - Versioned Alembic migrations, Docker multi-service orchestration, and GitHub Actions CI.

---

## Repository Structure

```text
realtime-multilingual-stt/
├── .github/workflows/ci.yml           # Lint, typecheck, Alembic, Pytest, Vitest, Vite build
├── backend/
│   ├── alembic/                       # Async Alembic migration environment & revisions
│   ├── app/
│   │   ├── api/v1/endpoints/          # Health, Transcriptions CRUD, WebSocket transcribe
│   │   ├── core/                      # Config, logging, ASGI middleware, global error handlers
│   │   ├── db/                        # Async SQLAlchemy engine & session lifecycle
│   │   ├── models/                    # Transcription ORM model
│   │   ├── repositories/              # Query, search, filter, sort, pagination repository
│   │   ├── schemas/                   # Strict Pydantic v2 REST & WebSocket schemas
│   │   ├── services/
│   │   │   ├── audio_processor.py     # Chunk validation, PCM16/PyAV decoding, rolling buffer
│   │   │   ├── realtime_session.py    # Streaming state & silence-pause utterance commits
│   │   │   ├── transcription_service.py
│   │   │   └── stt/                   # STTProvider interface, faster-whisper, Gemini adapter
│   │   └── main.py                    # FastAPI app factory & lifespan
│   ├── tests/                         # Pytest unit, API, migration, and WebSocket tests
│   ├── Dockerfile
│   ├── docker-entrypoint.sh
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   └── uv.lock
├── frontend/
│   ├── src/
│   │   ├── api/client.ts              # Typed HTTP client & error normalization
│   │   ├── components/                # Recorder studio, CRUD dashboard, modals, ErrorBoundary
│   │   ├── hooks/                     # useRealtimeTranscription Web Audio + WS hook
│   │   ├── types/                     # TypeScript API & WebSocket contracts
│   │   ├── utils/                     # Audio downsampling & formatting helpers
│   │   └── test/                      # Vitest + Testing Library unit/UI tests
│   ├── Dockerfile
│   ├── nginx.conf                     # SPA fallback & WebSocket-enabled API reverse proxy
│   └── package.json
├── docker-compose.yml                 # PostgreSQL 16 + FastAPI Backend + Nginx Frontend
├── .env.example
└── README.md
```

---

## Quick Start (Docker Compose — Recommended)

1. Copy the environment template:
   ```bash
   cp .env.example .env
   ```
2. Start PostgreSQL, Backend (auto-runs Alembic migrations), and Frontend:
   ```bash
   docker compose up --build
   ```
3. Open the application:
   - **Frontend Dashboard:** http://localhost:3000
   - **Backend OpenAPI Docs:** http://localhost:8000/docs
   - **Readiness Probe:** http://localhost:8000/api/v1/ready

> **First recording note:** When using `STT_PROVIDER=faster_whisper`, the first live transcription downloads the configured Whisper model (`WHISPER_MODEL_SIZE=small` by default) into the `whisper_models` Docker volume (`models_cache/` locally). Subsequent runs reuse the cached model.

---

## Local Development Setup (Without Full Docker Stack)

### 1. Database (PostgreSQL)
Start just PostgreSQL via Docker:
```bash
docker compose up -d postgres
```
Or point `DATABASE_URL` in `.env` to any managed PostgreSQL 16 instance (e.g., Neon, Supabase, RDS).

### 2. Backend (Python 3.11+)
```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 3. Frontend (Node.js 20+)
```bash
cd frontend
npm ci
npm run dev
```
Open http://localhost:5173 (Vite proxies `/api/*` HTTP & WebSocket calls to `http://localhost:8000`).

---

## API Reference

### REST Endpoints (`/api/v1`)
| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/v1/health` | Fast liveness check |
| `GET` | `/api/v1/ready` | Readiness check (config, PostgreSQL ping, STT provider status) |
| `POST` | `/api/v1/transcriptions` | Create a transcription record |
| `GET` | `/api/v1/transcriptions` | Paginated list with `search`, `language`, `status`, `sort_by`, `sort_order` |
| `GET` | `/api/v1/transcriptions/{id}` | Retrieve a transcription by UUID |
| `PATCH` | `/api/v1/transcriptions/{id}` | Partially update title, text, language, status, or segments |
| `DELETE` | `/api/v1/transcriptions/{id}` | Permanently delete a transcription (`204 No Content`) |

### Real-Time WebSocket Protocol (`/api/v1/ws/transcribe`)
1. Server accepts connection and sends `{"type": "session_started", "session_id": "...", "provider": "...", ...}`.
2. Client optionally sends JSON configuration:
   ```json
   {
     "type": "start",
     "title": "Hinglish Demo",
     "language": "auto",
     "audio_format": "pcm_s16le",
     "sample_rate": 16000,
     "auto_save": true
   }
   ```
3. Client streams binary audio frames (`pcm_s16le` 16 kHz mono frames or encoded WAV/WebM chunks when `audio_format="encoded"`).
4. Server emits real-time `partial` events:
   ```json
   {
     "type": "partial",
     "session_id": "...",
     "committed_text": "...",
     "interim_text": "...",
     "full_text": "...",
     "primary_language": "mixed",
     "detected_languages": ["hi", "en"],
     "segments": [],
     "duration_seconds": 3.5,
     "rms": 0.042
   }
   ```
5. Client sends `{"type": "stop", "save": true}` -> server emits `final` and (when `save` is true and speech was captured) `saved` containing the persisted `TranscriptionRecord`.

---

## Verification & Quality Checks

### Backend
```bash
cd backend
ruff check .
mypy app tests
pytest -v
```

### Frontend
```bash
cd frontend
npm run typecheck
npm test
npm run build
```

---

## Cloud Deployment Guide

### Option A: Vercel (Frontend + FastAPI Fluid Compute) + Neon PostgreSQL
1. Provision a free **PostgreSQL** database on Neon and run `alembic upgrade head` using your `postgresql+asyncpg://USER:PASSWORD@HOST:5432/DBNAME?ssl=require` DSN (direct non-pooled hostname recommended for `asyncpg` + migrations).
2. Deploy `backend/` on **Vercel** (**Root Directory:** `backend`, **Application Preset:** `FastAPI`):
   - Vercel uses `pyproject.toml` + `uv.lock` (`[tool.uv] package = false`) and detects `app/main.py` (`app`).
   - Set environment variables: `APP_ENV=production`, `DEBUG=false`, `LOG_FORMAT=json`, `DATABASE_URL=...`, `STT_PROVIDER=gemini`, `GEMINI_API_KEY=...`, `GEMINI_LIVE_MODEL=gemini-3.5-flash-lite`, and `CORS_ORIGINS=["https://your-frontend-domain"]`.
3. Deploy `frontend/` on **Vercel** (**Root Directory:** `frontend`, **Framework Preset:** `Vite`):
   - Set `VITE_API_BASE_URL=https://your-backend-domain/api/v1` and `VITE_WS_BASE_URL=wss://your-backend-domain/api/v1`.
   - Ensure `CORS_ORIGINS` on the backend includes your deployed `https://` frontend URL, then redeploy the backend.

### Option B: Docker / Render / Railway / Fly.io + Managed PostgreSQL
1. Deploy `backend/Dockerfile` (`docker-entrypoint.sh` automatically runs `alembic upgrade head` before booting `uvicorn` with WebSocket keepalive flags):
   - Use `STT_PROVIDER=faster_whisper` (`WHISPER_MODEL_SIZE=small`, `WHISPER_DEVICE=cpu`, `WHISPER_COMPUTE_TYPE=int8`) on hosts with ≥ 2 GB RAM, or `STT_PROVIDER=gemini` (`GEMINI_LIVE_MODEL=gemini-3.5-flash-lite`) on 512 MB free instances.
2. Deploy `frontend/` (`frontend/Dockerfile` with `nginx.conf` WebSocket proxy, or static build on Vercel/Cloudflare Pages) over HTTPS so browsers allow microphone access (`navigator.mediaDevices.getUserMedia`).
