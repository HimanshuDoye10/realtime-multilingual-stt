#!/bin/sh
set -eu

echo "Running database migrations..."
alembic upgrade head

PORT="${PORT:-8000}"
echo "Starting Uvicorn on port ${PORT}..."
exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port "${PORT}" \
    --ws-ping-interval 30 \
    --ws-ping-timeout 60
