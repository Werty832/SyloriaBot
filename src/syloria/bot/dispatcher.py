"""aiogram bot and dispatcher factories."""

from __future__ import annotations

from aiogram import Bot, Dispatcher

from syloria.bot.routers import create_root_router
from syloria.config import Settings
from syloria.services.inbox import InboxMiddleware

# Business Updates must be requested explicitly. The application does not
# register business handlers yet, but the delivery contract is fixed here so the
# next stage can add handlers without changing infrastructure.
BUSINESS_ALLOWED_UPDATES: tuple[str, ...] = (
    "business_connection",
    "business_message",
    "edited_business_message",
    "deleted_business_messages",
)


def create_bot(settings: Settings) -> Bot:
    """Create a Bot without starting network activity."""

    return Bot(token=settings.bot_token_value)


def create_dispatcher() -> Dispatcher:
    """Create a dispatcher with the application router tree attached."""

    dispatcher = Dispatcher()
    dispatcher.include_router(create_root_router())
    # The inbox middleware deduplicates every Update via processing_events.
    # It reads ``database`` from workflow data at call time.
    dispatcher.update.outer_middleware(InboxMiddleware())
    return dispatcher
