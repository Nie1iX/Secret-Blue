import asyncio
from types import SimpleNamespace

from aiogram.enums import ChatType
from aiogram.filters.command import CommandObject
from aiogram.types import User

from secret_blue.issues import ISSUE_USAGE, create_issue_router, format_issue


class RecordingBot:
    def __init__(self) -> None:
        self.messages: list[tuple[int, str, str | None]] = []

    async def send_message(self, chat_id: int, text: str, *, parse_mode: str | None = None) -> None:
        self.messages.append((chat_id, text, parse_mode))


class RecordingMessage:
    def __init__(self, user: User) -> None:
        self.from_user = user
        self.replies: list[tuple[str, str | None]] = []

    async def answer(self, text: str, *, parse_mode: str | None = None) -> None:
        self.replies.append((text, parse_mode))


def _handler(router, name: str):
    return next(
        candidate.callback
        for candidate in router.message.handlers
        if candidate.callback.__name__ == name
    )


def test_formats_issue_with_safe_username_and_blockquote():
    user = User(id=7, is_bot=False, first_name="Ada", username="ada")

    assert format_issue(user, "Please add <feature>.") == (
        '<a href="https://t.me/ada">@ada</a>\n'
        "<blockquote>Please add &lt;feature&gt;.</blockquote>"
    )


def test_issue_handler_forwards_private_message_to_configured_chat():
    router = create_issue_router(123456789)
    user = User(id=7, is_bot=False, first_name="Ada", username="ada")
    message = RecordingMessage(user)
    bot = RecordingBot()

    asyncio.run(
        _handler(router, "issue")(
            message,
            CommandObject(command="issue", args="Please add <feature>."),
            bot,
        )
    )

    assert bot.messages == [
        (
            123456789,
            '<a href="https://t.me/ada">@ada</a>\n'
            "<blockquote>Please add &lt;feature&gt;.</blockquote>",
            "HTML",
        )
    ]


def test_issue_handler_explains_usage_without_text():
    router = create_issue_router(123456789)
    message = RecordingMessage(User(id=7, is_bot=False, first_name="Ada"))

    asyncio.run(_handler(router, "issue")(message, CommandObject(command="issue"), RecordingBot()))

    assert message.replies == [(ISSUE_USAGE, "HTML")]


def test_issue_handler_is_private_only():
    router = create_issue_router(123456789)
    chat_type_filter = router.message.handlers[0].filters[1].callback

    assert chat_type_filter(SimpleNamespace(chat=SimpleNamespace(type=ChatType.PRIVATE)))
    assert not chat_type_filter(SimpleNamespace(chat=SimpleNamespace(type=ChatType.GROUP)))
