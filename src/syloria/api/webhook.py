"""Telegram webhook endpoint.

Only the transport concerns are implemented in this stage: secret validation,
body limits, JSON parsing and handing the Update to aiogram. Business handlers
are added in the next stage.
"""

from __future__ import annotations

import logging

from aiogram.types import Update
from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError

from syloria.security import verify_webhook_secret

logger = logging.getLogger(__name__)

router = APIRouter(tags=["telegram"])

WEBHOOK_PATH = "/telegram/webhook"


@router.post(WEBHOOK_PATH, include_in_schema=False)
async def telegram_webhook(request: Request) -> dict[str, bool]:
    context = request.app.state.ctx
    settings = context.settings

    if settings.bot_mode != "webhook":
        raise HTTPException(status_code=404)

    provided_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
    if not verify_webhook_secret(settings.webhook_secret_value, provided_secret):
        raise HTTPException(status_code=403)

    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON body") from exc

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Update must be a JSON object")

    if context.bot is None or context.dispatcher is None:
        raise HTTPException(status_code=503)

    try:
        update = Update.model_validate(payload)
    except ValidationError:
        # Telegram will not resend a structurally invalid Update; acknowledge it
        # without logging its content.
        logger.warning("Ignored malformed Telegram update")
        return {"ok": True}

    await context.dispatcher.feed_update(context.bot, update)
    return {"ok": True}
