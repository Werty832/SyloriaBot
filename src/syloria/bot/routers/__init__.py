"""aiogram routers."""

from aiogram import Router

from syloria.bot.routers.business import create_business_router


def create_root_router() -> Router:
    """Create a new root router for a single dispatcher instance."""

    root = Router(name="root")
    root.include_router(create_business_router())
    return root


__all__ = ["create_root_router"]
