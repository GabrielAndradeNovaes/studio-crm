#!/usr/bin/env sh
set -eu

if [ "${RUN_MIGRATIONS_ON_STARTUP:-true}" = "true" ]; then
  echo "[entrypoint] Adquirindo advisory lock no PostgreSQL e executando migrations Alembic..."
  python - <<'PY'
import asyncio
import subprocess
import sys
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine
from app.core.config import get_settings

LOCK_ID = 84729104

async def run_locked_migrations() -> None:
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL, pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            await conn.execute(sa.text("SELECT pg_advisory_lock(:id)"), {"id": LOCK_ID})
            try:
                subprocess.run(["alembic", "upgrade", "head"], check=True)
            finally:
                await conn.execute(sa.text("SELECT pg_advisory_unlock(:id)"), {"id": LOCK_ID})
    finally:
        await engine.dispose()

try:
    asyncio.run(run_locked_migrations())
except Exception as exc:
    print(f"[entrypoint] Falha ao aplicar migrations: {exc}", file=sys.stderr)
    sys.exit(1)
PY

  python -m app.cli seed-superadmin --if-configured
fi

echo "[entrypoint] Iniciando Gunicorn + UvicornWorker (workers=${WEB_CONCURRENCY:-2})..."
exec gunicorn app.main:app \
  --worker-class uvicorn.workers.UvicornWorker \
  --workers "${WEB_CONCURRENCY:-2}" \
  --bind "0.0.0.0:8000" \
  --timeout "${GUNICORN_TIMEOUT:-60}" \
  --graceful-timeout "${GUNICORN_GRACEFUL_TIMEOUT:-30}" \
  --keep-alive 5 \
  --access-logfile - \
  --error-logfile -
