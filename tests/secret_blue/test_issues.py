import asyncio
from types import SimpleNamespace

from aiogram.enums import ChatType
from aiogram.filters.command import CommandObject
from aiogram.types import User

from secret_blue.issues import create_issue_router, format_issue
from secret_blue.settings_store import SettingsStore


class RecordingBot:
    def __init__(self) -> None:
        self.messages: list[tuple[int, str, str | None]] = []

    async def send_message(self, chat_id: int, text: str, *, parse_mode: str | None = None) -> None:
        self.messages.append((chat_id, text, parse_mode))


class RecordingMessage:
    def __init__(self, user: User) -> None:
        self.chat = SimpleNamespace(type=ChatType.PRIVATE)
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


def _issue_router(tmp_path):
    return create_issue_router(123456789, SettingsStore(tmp_path / "bot.db"))


def test_formats_issue_with_safe_username_and_blockquote():
    user = User(id=7, is_bot=False, first_name="Ada", username="ada")

    assert format_issue(user, "Please add <feature>.") == (
        '<a href="https://t.me/ada">@ada</a>\n'
        "<blockquote>Please add &lt;feature&gt;.</blockquote>"
    )


def test_issue_handler_confirms_delivery_in_the_users_language(tmp_path):
    router = _issue_router(tmp_path)
    user = User(id=7, is_bot=False, first_name="Ada", username="ada", language_code="en")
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
    assert message.replies == [("Your message has been sent to the developer.", None)]


def test_issue_handler_explains_usage_in_the_users_language(tmp_path):
    router = _issue_router(tmp_path)
    message = RecordingMessage(User(id=7, is_bot=False, first_name="Ada"))

    asyncio.run(_handler(router, "issue")(message, CommandObject(command="issue"), RecordingBot()))

    assert message.replies == [
        (
            "To send a message to the developer, write /issue and a detailed message, "
            "for example:\n<pre>/issue Please add the ability to ...</pre>",
            "HTML",
        )
    ]


def test_issue_handler_is_private_only(tmp_path):
    router = _issue_router(tmp_path)
    chat_type_filter = router.message.handlers[0].filters[1].callback

    assert chat_type_filter(SimpleNamespace(chat=SimpleNamespace(type=ChatType.PRIVATE)))
    assert not chat_type_filter(SimpleNamespace(chat=SimpleNamespace(type=ChatType.GROUP)))
