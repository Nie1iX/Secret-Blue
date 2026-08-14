"""Localized messages and inline keyboards for the Telegram game UI."""

from collections.abc import Iterable

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from secret_blue.domain import MAX_PLAYERS, Lobby, Player
from secret_blue.game import ElectionResult, Match
from secret_blue.game_callbacks import GameCallback, HomeCallback
from secret_blue.i18n import Translator


def main_menu_keyboard(translator: Translator, chat_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text=translator.text("menu.create"),
        callback_data=GameCallback(chat_id=chat_id, operation="lobby_create", value="go"),
    )
    builder.button(
        text=translator.text("menu.settings"),
        callback_data=GameCallback(chat_id=chat_id, operation="group_settings", value="go"),
    )
    builder.adjust(1)
    return builder.as_markup()


def lobby_keyboard(translator: Translator, lobby: Lobby) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for operation, key in (
        ("lobby_join", "menu.join"),
        ("lobby_start", "menu.start"),
        ("lobby_cancel", "menu.cancel"),
    ):
        builder.button(
            text=translator.text(key),
            callback_data=GameCallback(chat_id=lobby.chat_id, operation=operation, value="go"),
        )
    builder.adjust(1, 2)
    return builder.as_markup()


def lobby_text(translator: Translator, lobby: Lobby, key: str = "lobby.created") -> str:
    panel_key = {
        "lobby.created": "lobby.panel.created",
        "lobby.exists": "lobby.panel.exists",
    }.get(key, key)
    return players_text(translator, panel_key, lobby.players.values())


def players_text(translator: Translator, key: str, players: Iterable[Player]) -> str:
    values = list(players)
    return translator.text(
        key,
        count=len(values),
        total=MAX_PLAYERS,
        players=", ".join(player.name for player in values) or "—",
    )


def private_home_keyboard(
    translator: Translator, bot_username: str, *, can_leave: bool = False
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text=translator.text("home.create"), url=f"https://t.me/{bot_username}?startgroup=true"
    )
    for operation, key in (
        ("rules", "home.rules"),
        ("symbols", "home.symbols"),
        ("language", "home.language"),
        ("stats", "home.stats"),
    ):
        builder.button(text=translator.text(key), callback_data=HomeCallback(operation=operation))
    if can_leave:
        builder.button(
            text=translator.text("home.leave"), callback_data=HomeCallback(operation="leave")
        )
    builder.adjust(1, 2, 2, 1)
    return builder.as_markup()


def private_home_text(
    translator: Translator, user_name: str, game: Lobby | Match, group_name: str
) -> str:
    key = "home.lobby" if isinstance(game, Lobby) else "home.game"
    return translator.text(
        key,
        name=user_name,
        group_name=group_name,
        count=len(game.players),
        total=MAX_PLAYERS,
    )


def completed_vote_text(
    translator: Translator,
    match: Match,
    result: ElectionResult,
    base_text: str | None = None,
) -> str:
    """Render vote progress and its outcome as one final group message."""
    assert match.votes is not None
    base = status_text(translator, match)
    if base_text is not None:
        base = "\n\n".join(base_text.split("\n\n")[:-2])
    progress = translator.text(
        "stats.votes", count=len(match.votes), total=len(match.alive_player_ids)
    )
    result_key = "vote.passed" if result is ElectionResult.PASSED else "vote.failed"
    return f"{base}\n\n{progress}\n\n{translator.text(result_key)}"


def group_settings_keyboard(
    translator: Translator, chat_id: int, timeout_minutes: int
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text=translator.text("home.language"),
        callback_data=GameCallback(chat_id=chat_id, operation="group_language", value="go"),
    )
    for minutes in range(3, 8):
        prefix = "✅ " if minutes == timeout_minutes else ""
        builder.button(
            text=f"{prefix}{minutes} {translator.text('menu.minutes')}",
            callback_data=GameCallback(
                chat_id=chat_id, operation="group_timeout", value=str(minutes)
            ),
        )
    builder.adjust(1, 3, 2)
    return builder.as_markup()


def status_text(translator: Translator, match: Match) -> str:
    """Return a compact public board header for a game prompt."""
    president = "—" if match.president_id is None else match.players[match.president_id].name
    return translator.text(
        "status.header",
        round=match.round_number,
        president=president,
        liberal=match.liberal_policies,
        fascist=match.fascist_policies,
        failed=match.failed_elections,
    )
