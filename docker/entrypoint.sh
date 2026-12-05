#!/bin/sh
set -eu

echo "Waiting for PostgreSQL to become available..."
python - <<'PY'
import asyncio
import os
import sys

import asyncpg


async def wait() -> None:
    url = os.environ.get("DATABASE_URL", "")
    if not url.startswith("postgresql+asyncpg://"):
        print("DATABASE_URL must use postgresql+asyncpg://", file=sys.stderr)
        raise SystemExit(1)

    dsn = url.replace("postgresql+asyncpg://", "postgresql://", 1)
    last_error: Exception | None = None
    for attempt in range(30):
        try:
            connection = await asyncpg.connect(dsn=dsn, timeout=5)
            await connection.close()
            print("PostgreSQL is available.")
            return
        except Exception as exc:  # noqa: BLE001 - startup retry loop
            last_error = exc
            await asyncio.sleep(2)
    print(f"PostgreSQL did not become available: {last_error}", file=sys.stderr)
    raise SystemExit(1)


asyncio.run(wait())
PY

echo "Applying database migrations..."
alembic upgrade head

echo "Starting Syloria..."
exec uvicorn syloria.app:create_app --factory \
    --host "${APP_HOST:-0.0.0.0}" \
    --port "${APP_PORT:-8000}"
