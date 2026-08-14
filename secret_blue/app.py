"""Application entry point."""

import asyncio
from random import Random

from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.types import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats

from secret_blue.config import Settings, load_settings
from secret_blue.game_handlers import create_game_router
from secret_blue.game_persistence import GamePersistence
from secret_blue.game_store import GameStore
from secret_blue.handlers import create_router
from secret_blue.i18n import (
    DEFAULT_LANGUAGE,
    I18N,
    SUPPORTED_LANGUAGES,
    LocaleMiddleware,
    Translator,
)
from secret_blue.issues import create_issue_router
from secret_blue.settings_store import SettingsStore
from secret_blue.statistics_store import StatisticsStore


PRIVATE_COMMAND_NAMES = ("start", "settings", "help", "rules", "symbols", "ping")
GROUP_COMMAND_NAMES = (
    "start",
    "newgame",
    "join",
    "leave",
    "start_game",
    "cancelgame",
    "board",
    "votes",
    "stats",
    "calltovote",
    "grouplanguage",
    "help",
    "rules",
    "symbols",
    "ping",
)


def _commands(names: tuple[str, ...], language: str) -> list[BotCommand]:
    translator = Translator(language)
    return [
        BotCommand(command=name, description=translator.text(f"command.{name}")) for name in names
    ]


def private_commands(
    language: str = DEFAULT_LANGUAGE, *, issue_enabled: bool = False
) -> list[BotCommand]:
    """Return commands shown in private chats."""
    names = PRIVATE_COMMAND_NAMES + (("issue",) if issue_enabled else ())
    return _commands(names, language)


def group_commands(language: str = DEFAULT_LANGUAGE) -> list[BotCommand]:
    """Return commands shown in groups."""
    return _commands(GROUP_COMMAND_NAMES, language)


async def set_commands(bot: Bot, issue_enabled: bool = False) -> None:
    """Configure Telegram command menus by chat scope."""
    private_scope = BotCommandScopeAllPrivateChats()
    group_scope = BotCommandScopeAllGroupChats()
    await bot.set_my_commands(private_commands(issue_enabled=issue_enabled), scope=private_scope)
    await bot.set_my_commands(group_commands(), scope=group_scope)
    for language in sorted(SUPPORTED_LANGUAGES):
        await bot.set_my_commands(
            private_commands(language, issue_enabled=issue_enabled),
            scope=private_scope,
            language_code=language,
        )
        await bot.set_my_commands(
            group_commands(language), scope=group_scope, language_code=language
        )


def create_dispatcher(store: SettingsStore, issues_chat_id: int | None = None) -> Dispatcher:
    """Build the application's aiogram dispatcher."""
    dispatcher = Dispatcher()
    dispatcher.include_router(create_router(store))
    if issues_chat_id is not None:
        dispatcher.include_router(create_issue_router(issues_chat_id, store))
    dispatcher.include_router(
        create_game_router(
            GameStore(Random(), GamePersistence(store.database_path)),
            store,
            StatisticsStore(store.database_path),
        )
    )
    LocaleMiddleware(I18N, store).setup(dispatcher)
    return dispatcher


async def run(settings: Settings) -> None:
    """Run the bot until polling stops."""
    bot = Bot(settings.bot_token, session=AiohttpSession(proxy=settings.proxy_url))
    try:
        await set_commands(bot, issue_enabled=settings.issues_chat_id is not None)
        await create_dispatcher(
            SettingsStore(settings.database_path), settings.issues_chat_id
        ).start_polling(bot)
    finally:
        await bot.session.close()


def main() -> None:
    """Run the configured application."""
    asyncio.run(run(load_settings()))


if __name__ == "__main__":
    main()
