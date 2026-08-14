"""Private user feedback forwarded to a configured developer chat."""

from html import escape

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.filters.command import CommandObject
from aiogram.types import Message, User

from secret_blue.i18n import DEFAULT_LANGUAGE, Translator
from secret_blue.settings_store import SettingsStore


def format_issue(user: User, text: str) -> str:
    """Format escaped feedback with a link to its author."""
    if user.username:
        author = f'<a href="https://t.me/{user.username}">@{user.username}</a>'
    else:
        author = f'<a href="tg://user?id={user.id}">{escape(user.full_name)}</a>'
    return f"{author}\n<blockquote>{escape(text)}</blockquote>"


def create_issue_router(issues_chat_id: int, settings: SettingsStore) -> Router:
    """Forward private `/issue` messages to the configured developer chat."""
    router = Router(name="issues")

    @router.message(Command("issue"), F.chat.type == ChatType.PRIVATE)
    async def issue(message: Message, command: CommandObject, bot: Bot) -> None:
        if message.from_user is None:
            return
        translator = Translator(
            settings.user_language(message.from_user.id)
            or message.from_user.language_code
            or DEFAULT_LANGUAGE
        )
        text = (command.args or "").strip()
        if not text:
            await message.answer(translator.text("issue.usage"), parse_mode="HTML")
            return
        await bot.send_message(
            issues_chat_id,
            format_issue(message.from_user, text),
            parse_mode="HTML",
        )
        await message.answer(translator.text("issue.sent"))

    return router
