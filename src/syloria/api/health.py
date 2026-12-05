"""Liveness and readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])


@router.get("/health/live", summary="Application liveness")
async def live() -> dict[str, str]:
    """Return 200 while the process is running."""

    return {"status": "ok"}


@router.get("/health/ready", summary="Application readiness")
async def ready(request: Request) -> JSONResponse:
    """Return 200 only when PostgreSQL is reachable."""

    context = request.app.state.ctx
    try:
        await context.database.ping()
    except Exception:
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    return JSONResponse(status_code=200, content={"status": "ready"})
