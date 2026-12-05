"""Application lifespan and shared resource container."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass

from aiogram import Bot, Dispatcher
from fastapi import FastAPI

from syloria.bot import BUSINESS_ALLOWED_UPDATES, create_bot, create_dispatcher
from syloria.config import Settings
from syloria.core.logging import setup_logging
from syloria.database.session import Database
from syloria.storage.base import Storage
from syloria.storage.local import LocalStorage

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class AppContext:
    """Resources shared by API routes and future background jobs."""

    settings: Settings
    database: Database
    storage: Storage
    bot: Bot | None = None
    dispatcher: Dispatcher | None = None
    polling_task: asyncio.Task[None] | None = None


def _log_polling_result(task: asyncio.Task[None]) -> None:
    if task.cancelled():
        return
    error = task.exception()
    if error is not None:
        # Do not log exception text: it may contain request data.
        logger.error("Telegram polling stopped unexpectedly: %s", type(error).__name__)


def build_lifespan(settings: Settings):
    """Create the FastAPI lifespan bound to *settings*."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        setup_logging(
            level=settings.log_level,
            secrets=(
                settings.bot_token_value,
                settings.webhook_secret_value or "",
                settings.database_url,
            ),
        )

        storage = LocalStorage(settings.storage_path)
        await storage.ensure_ready()

        database = Database(settings.database_url)

        bot: Bot | None = None
        dispatcher: Dispatcher | None = None
        if settings.bot_mode in {"polling", "webhook"}:
            bot = create_bot(settings)
            dispatcher = create_dispatcher()
            # Workflow data shared with every Update handler and middleware.
            dispatcher["database"] = database
            dispatcher["storage"] = storage

        context = AppContext(
            settings=settings,
            database=database,
            storage=storage,
            bot=bot,
            dispatcher=dispatcher,
        )
        app.state.ctx = context

        try:
            if settings.bot_mode == "webhook" and bot is not None:
                if settings.telegram_webhook_url:
                    # Fail-fast: a registration error aborts startup. The
                    # exception propagates to the ASGI server and the finally
                    # block below releases all acquired resources.
                    await bot.set_webhook(
                        url=settings.telegram_webhook_url,
                        secret_token=settings.webhook_secret_value,
                        allowed_updates=list(BUSINESS_ALLOWED_UPDATES),
                    )
                    logger.info("Telegram webhook registered")
                else:
                    logger.warning(
                        "BOT_MODE=webhook but TELEGRAM_WEBHOOK_URL is not set; "
                        "the endpoint is served but Telegram will not deliver updates"
                    )

            if settings.bot_mode == "polling" and not settings.is_test and dispatcher and bot:
                context.polling_task = asyncio.create_task(
                    dispatcher.start_polling(
                        bot,
                        allowed_updates=list(BUSINESS_ALLOWED_UPDATES),
                        handle_signals=False,
                    )
                )
                context.polling_task.add_done_callback(_log_polling_result)
                logger.info("Telegram polling started")

            yield
        finally:
            if context.polling_task is not None:
                context.polling_task.cancel()
                with suppress(asyncio.CancelledError):
                    await context.polling_task
            if bot is not None:
                await bot.session.close()
            await database.dispose()
            logger.info("Application resources released")

    return lifespan
