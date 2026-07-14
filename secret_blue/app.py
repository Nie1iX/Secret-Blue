"""Application entry point."""

import asyncio
from random import Random

from aiogram import Bot, Dispatcher

from secret_blue.config import Settings, load_settings
from secret_blue.handlers import create_router
from secret_blue.game_handlers import create_game_router
from secret_blue.game_persistence import GamePersistence
from secret_blue.game_store import GameStore
from secret_blue.i18n import I18N, LocaleMiddleware
from secret_blue.settings_store import SettingsStore
from secret_blue.statistics_store import StatisticsStore


def create_dispatcher(store: SettingsStore) -> Dispatcher:
    """Build the application's aiogram dispatcher."""
    dispatcher = Dispatcher()
    dispatcher.include_router(create_router(store))
    dispatcher.include_router(
        create_game_router(
            GameStore(Random(), GamePersistence(store.database_path)), store, StatisticsStore(store.database_path)
        )
    )
    LocaleMiddleware(I18N, store).setup(dispatcher)
    return dispatcher


async def run(settings: Settings) -> None:
    """Run the bot until polling stops."""
    bot = Bot(settings.bot_token)
    try:
        await create_dispatcher(SettingsStore(settings.database_path)).start_polling(bot)
    finally:
        await bot.session.close()


def main() -> None:
    """Run the configured application."""
    asyncio.run(run(load_settings()))


if __name__ == "__main__":
    main()
