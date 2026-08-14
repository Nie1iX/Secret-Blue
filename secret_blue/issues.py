"""Private user feedback forwarded to a configured developer chat."""

from html import escape

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.filters.command import CommandObject
from aiogram.types import Message, User


ISSUE_USAGE = (
    "Чтобы отправить обращение разработчику, напишите /issue и подробный текст обращения, "
    "например:\n<pre>/issue Прошу добавить возможность ...</pre>"
)


def format_issue(user: User, text: str) -> str:
    """Format escaped feedback with a link to its author."""
    if user.username:
        author = f'<a href="https://t.me/{user.username}">@{user.username}</a>'
    else:
        author = f'<a href="tg://user?id={user.id}">{escape(user.full_name)}</a>'
    return f"{author}\n<blockquote>{escape(text)}</blockquote>"


def create_issue_router(issues_chat_id: int) -> Router:
    """Forward private `/issue` messages to the configured developer chat."""
    router = Router(name="issues")

    @router.message(Command("issue"), F.chat.type == ChatType.PRIVATE)
    async def issue(message: Message, command: CommandObject, bot: Bot) -> None:
        text = (command.args or "").strip()
        if not text:
            await message.answer(ISSUE_USAGE, parse_mode="HTML")
            return
        if message.from_user is None:
            return
        await bot.send_message(
            issues_chat_id,
            format_issue(message.from_user, text),
            parse_mode="HTML",
        )

    return router
