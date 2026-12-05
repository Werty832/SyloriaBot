"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI

from syloria import __version__
from syloria.api import health_router, webhook_router
from syloria.api.errors import register_exception_handlers
from syloria.config import Settings, get_settings
from syloria.core.lifecycle import build_lifespan
from syloria.core.middleware import BodySizeLimitMiddleware, RequestIdMiddleware

WEBHOOK_MAX_BODY_BYTES = 1_048_576


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the ASGI application.

    The factory does not connect to the database or Telegram at import time.
    Resource setup happens in the lifespan, which makes tests and CLI tooling
    predictable.
    """

    resolved = settings or get_settings()
    expose_docs = not resolved.is_production

    app = FastAPI(
        title=resolved.app_name,
        version=__version__,
        lifespan=build_lifespan(resolved),
        docs_url="/docs" if expose_docs else None,
        redoc_url="/redoc" if expose_docs else None,
        openapi_url="/openapi.json" if expose_docs else None,
    )

    app.add_middleware(BodySizeLimitMiddleware, max_body_size=WEBHOOK_MAX_BODY_BYTES)
    app.add_middleware(RequestIdMiddleware)

    app.include_router(health_router)
    app.include_router(webhook_router)

    register_exception_handlers(app)
    return app
