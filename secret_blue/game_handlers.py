"""aiogram handlers for the Secret Blue game lifecycle."""

import asyncio
from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus, ChatType
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, User
from aiogram.utils.keyboard import InlineKeyboardBuilder

from secret_blue.development import fill_lobby, is_development_player, perform_development_actions
from secret_blue.domain import JoinResult, LeaveResult, Lobby, Player, StartResult
from secret_blue.game import Action, ElectionResult, GamePlayer, Match, Phase, Policy, Role
from secret_blue.game_callbacks import GameCallback, HomeCallback
from secret_blue.game_store import CreateResult, GameStore
from secret_blue.game_timeouts import clear_prompt_keyboards, watch_turn_timeouts
from secret_blue.game_views import (
    completed_vote_text,
    group_settings_keyboard,
    lobby_keyboard,
    lobby_text,
    main_menu_keyboard,
    private_home_keyboard,
    private_home_text,
    status_text,
)
from secret_blue.handlers import LANGUAGE_LABELS, language_keyboard
from secret_blue.i18n import DEFAULT_LANGUAGE, Translator
from secret_blue.settings_store import SettingsStore
from secret_blue.statistics_store import StatisticsStore


__all__ = ["GameCallback", "HomeCallback", "create_game_router"]


START_GAME_COMMANDS = ("start_game", "startgame")


def profile_back_keyboard(translator: Translator) -> InlineKeyboardMarkup:
    """Build the common navigation control for private profile screens."""
    builder = InlineKeyboardBuilder()
    builder.button(text=translator.text("home.back"), callback_data=HomeCallback(operation="back"))
    return builder.as_markup()


def help_key(chat_type: str) -> str:
    """Return the help text appropriate for a private or group chat."""
    return "help.private" if chat_type is ChatType.PRIVATE else "help.group"


def devfill_player_count(text: str | None) -> int | None:
    """Parse the optional number of virtual players from `/devfill N`."""
    parts = (text or "").split(maxsplit=1)
    if len(parts) < 2:
        return None
    try:
        return max(int(parts[1]), 0)
    except ValueError:
        return 0


def create_game_router(
    games: GameStore, settings: SettingsStore, statistics: StatisticsStore
) -> Router:
    """Create command and callback handlers for the game engine."""
    router = Router(name="game")
    timeout_task: asyncio.Task[None] | None = None

    async def finish_timed_match(
        bot: Bot, current_settings: SettingsStore, current_games: GameStore, match: Match
    ) -> None:
        await _finish(bot, current_settings, current_games, statistics, match)

    async def advance_timed_match(
        bot: Bot, current_settings: SettingsStore, current_games: GameStore, match: Match
    ) -> None:
        await _advance(bot, current_settings, current_games, match, statistics)

    async def start_timeout_watcher(bot: Bot) -> None:
        nonlocal timeout_task
        timeout_task = asyncio.create_task(
            watch_turn_timeouts(bot, games, settings, advance_timed_match, finish_timed_match)
        )

    async def stop_timeout_watcher() -> None:
        nonlocal timeout_task
        if timeout_task is None:
            return
        timeout_task.cancel()
        with suppress(asyncio.CancelledError):
            await timeout_task
        timeout_task = None

    router.startup.register(start_timeout_watcher)
    router.shutdown.register(stop_timeout_watcher)

    @router.message(Command("start"))
    async def start(message: Message, bot: Bot) -> None:
        translator = _translator(settings, message)
        if _is_group(message):
            await message.answer(
                translator.text("start.description"),
                reply_markup=main_menu_keyboard(translator, message.chat.id),
            )
            return
        await _send_private_home(bot, games, settings, _user(message))

    @router.callback_query(HomeCallback.filter(F.operation == "rules"))
    async def home_rules(callback: CallbackQuery, bot: Bot) -> None:
        await callback.answer()
        translator = _user_translator(settings, callback.from_user)
        await _edit_private_message(
            bot, callback, translator.text("rules.link"), profile_back_keyboard(translator)
        )

    @router.callback_query(HomeCallback.filter(F.operation == "symbols"))
    async def home_symbols(callback: CallbackQuery, bot: Bot) -> None:
        await callback.answer()
        translator = _user_translator(settings, callback.from_user)
        await _edit_private_message(
            bot, callback, translator.text("symbols.text"), profile_back_keyboard(translator)
        )

    @router.callback_query(HomeCallback.filter(F.operation == "language"))
    async def home_language(callback: CallbackQuery, bot: Bot) -> None:
        await callback.answer()
        translator = _user_translator(settings, callback.from_user)
        await _edit_private_message(
            bot,
            callback,
            translator.text("language.choose"),
            language_keyboard(
                "user",
                back_label=translator.text("home.back"),
                back_callback_data=HomeCallback(operation="back").pack(),
            ),
        )

    @router.callback_query(HomeCallback.filter(F.operation == "stats"))
    async def home_stats(callback: CallbackQuery, bot: Bot) -> None:
        await callback.answer()
        summary = statistics.player_statistics_all(callback.from_user.id)
        translator = _user_translator(settings, callback.from_user)
        await _edit_private_message(
            bot,
            callback,
            translator.text(
                "stats.private", games=summary.games, wins=summary.wins, survived=summary.survived
            ),
            profile_back_keyboard(translator),
        )

    @router.callback_query(HomeCallback.filter(F.operation == "back"))
    async def home_back(callback: CallbackQuery, bot: Bot) -> None:
        await callback.answer()
        await _send_private_home(bot, games, settings, callback.from_user, callback=callback)

    @router.callback_query(HomeCallback.filter(F.operation == "leave"))
    async def home_leave(callback: CallbackQuery, bot: Bot) -> None:
        game = games.active_game_for_player(callback.from_user.id)
        translator = _user_translator(settings, callback.from_user)
        if not isinstance(game, Lobby):
            await callback.answer(translator.text("lobby.leave_unavailable"), show_alert=True)
            return
        result = games.leave(game.chat_id, callback.from_user.id)
        await callback.answer(
            translator.text(_leave_result_key(result)), show_alert=result is not LeaveResult.LEFT
        )
        if result is LeaveResult.LEFT:
            await _refresh_lobby_message(bot, games, settings, game.chat_id)
            await _send_private_home(bot, games, settings, callback.from_user, callback=callback)

    @router.message(Command("help"))
    async def help_command(message: Message) -> None:
        await message.answer(_translator(settings, message).text(help_key(message.chat.type)))

    @router.message(Command("rules"))
    async def rules(message: Message) -> None:
        await message.answer(_translator(settings, message).text("rules.link"))

    @router.message(Command("symbols"))
    async def symbols(message: Message) -> None:
        await message.answer(_translator(settings, message).text("symbols.text"))

    @router.message(Command("ping"))
    async def ping(message: Message) -> None:
        await message.answer(_translator(settings, message).text("ping"))

    @router.message(Command("newgame"))
    async def new_game(message: Message, bot: Bot) -> None:
        if not _is_group(message):
            await message.answer(_translator(settings, message).text("group.only"))
            return
        await _create_lobby(bot, games, settings, message.chat.id, _user(message))

    @router.message(Command("devfill"))
    async def devfill(message: Message, bot: Bot) -> None:
        user = _user(message)
        if not _is_group(message) or not settings.is_bot_admin(user.id):
            return
        lobby = games.lobby(message.chat.id)
        player_count = devfill_player_count(getattr(message, "text", None))
        if lobby is None or player_count == 0 or not fill_lobby(lobby, player_count):
            return
        settings.start_development_game(message.chat.id, user.id)
        games.save(message.chat.id)
        await _refresh_lobby_message(bot, games, settings, message.chat.id)

    @router.message(Command("join"))
    async def join(message: Message, bot: Bot) -> None:
        if not _is_group(message):
            await message.answer(_translator(settings, message).text("group.only"))
            return
        user = _user(message)
        translator = _translator(settings, message)
        result = await _join_lobby(bot, games, settings, message.chat.id, user)
        if result is JoinResult.JOINED:
            await _refresh_lobby_message(bot, games, settings, message.chat.id)
            return
        await message.answer(translator.text(_join_result_key(result)))

    @router.message(Command("leave"))
    async def leave(message: Message, bot: Bot) -> None:
        if not _is_group(message):
            await message.answer(_translator(settings, message).text("group.only"))
            return
        result = games.leave(message.chat.id, _user_id(message))
        if result is LeaveResult.LEFT:
            await _refresh_lobby_message(bot, games, settings, message.chat.id)
        await message.answer(_translator(settings, message).text(_leave_result_key(result)))

    @router.callback_query(GameCallback.filter(F.operation == "lobby_create"))
    async def lobby_create(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        message = _group_callback_message(callback, callback_data)
        await callback.answer()
        if message is not None:
            await _create_lobby(bot, games, settings, message.chat.id, callback.from_user)

    @router.callback_query(GameCallback.filter(F.operation == "lobby_join"))
    async def lobby_join(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        message = _group_callback_message(callback, callback_data)
        if message is None:
            await callback.answer()
            return
        result = await _join_lobby(bot, games, settings, message.chat.id, callback.from_user)
        if result is JoinResult.JOINED:
            await callback.answer()
            await _refresh_lobby_message(bot, games, settings, message.chat.id, message.message_id)
        else:
            await callback.answer(
                _user_translator(settings, callback.from_user).text(_join_result_key(result)),
                show_alert=True,
            )

    @router.callback_query(GameCallback.filter(F.operation == "lobby_start"))
    async def lobby_start(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        message = _group_callback_message(callback, callback_data)
        if message is None:
            await callback.answer()
            return
        await callback.answer()
        await _start_game(bot, games, settings, statistics, message.chat.id, callback.from_user)

    @router.callback_query(GameCallback.filter(F.operation == "lobby_cancel"))
    async def lobby_cancel(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        message = _group_callback_message(callback, callback_data)
        if message is None:
            await callback.answer()
            return
        await callback.answer()
        await _cancel_game(bot, games, settings, message.chat.id, callback.from_user)

    @router.callback_query(GameCallback.filter(F.operation == "group_settings"))
    async def group_settings(
        callback: CallbackQuery, callback_data: GameCallback, bot: Bot
    ) -> None:
        message = _group_callback_message(callback, callback_data)
        if message is None:
            await callback.answer()
            return
        translator = _group_translator(settings, message.chat.id)
        if not await _is_group_admin(bot, message.chat.id, callback.from_user.id):
            await callback.answer(translator.text("settings.admin_only"), show_alert=True)
            return
        timeout = settings.chat_timeout_minutes(message.chat.id)
        language = settings.chat_language(message.chat.id) or DEFAULT_LANGUAGE
        await callback.answer()
        await bot.send_message(
            message.chat.id,
            translator.text("settings.group", language=LANGUAGE_LABELS[language], minutes=timeout),
            reply_markup=group_settings_keyboard(translator, message.chat.id, timeout),
        )

    @router.callback_query(GameCallback.filter(F.operation == "group_language"))
    async def group_language(
        callback: CallbackQuery, callback_data: GameCallback, bot: Bot
    ) -> None:
        message = _group_callback_message(callback, callback_data)
        if message is None or not await _is_group_admin(
            bot, message.chat.id, callback.from_user.id
        ):
            await callback.answer()
            return
        await callback.answer()
        await bot.send_message(
            message.chat.id,
            _group_translator(settings, message.chat.id).text("language.choose"),
            reply_markup=language_keyboard("chat"),
        )

    @router.callback_query(GameCallback.filter(F.operation == "group_timeout"))
    async def group_timeout(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        message = _group_callback_message(callback, callback_data)
        if message is None or not await _is_group_admin(
            bot, message.chat.id, callback.from_user.id
        ):
            await callback.answer()
            return
        try:
            timeout = int(callback_data.value)
            settings.set_chat_timeout_minutes(message.chat.id, timeout)
        except ValueError:
            await callback.answer()
            return
        await callback.answer()
        translator = _group_translator(settings, message.chat.id)
        await bot.edit_message_reply_markup(
            chat_id=message.chat.id,
            message_id=message.message_id,
            reply_markup=group_settings_keyboard(translator, message.chat.id, timeout),
        )

    @router.message(Command(*START_GAME_COMMANDS))
    async def start_game(message: Message, bot: Bot) -> None:
        if not _is_group(message):
            await message.answer(_translator(settings, message).text("group.only"))
            return
        await _start_game(bot, games, settings, statistics, message.chat.id, _user(message))

    @router.message(Command("cancelgame"))
    async def cancel_game(message: Message, bot: Bot) -> None:
        if not _is_group(message):
            await message.answer(_translator(settings, message).text("group.only"))
            return
        await _cancel_game(bot, games, settings, message.chat.id, _user(message))

    @router.message(Command("board"))
    async def board(message: Message) -> None:
        match = games.match(message.chat.id)
        if match is None:
            await message.answer(_translator(settings, message).text("lobby.missing"))
            return
        await message.answer(_board(_translator(settings, message), match))

    @router.message(Command("votes"))
    async def votes(message: Message) -> None:
        match = games.match(message.chat.id)
        translator = _translator(settings, message)
        if match is None or match.phase is not Phase.VOTE or match.votes is None:
            await message.answer(translator.text("stats.missing"))
            return
        await message.answer(
            translator.text(
                "stats.votes", count=len(match.votes), total=len(match.alive_player_ids)
            )
        )

    @router.message(Command("stats"))
    async def statistics_command(message: Message) -> None:
        if not _is_group(message):
            await message.answer(_translator(settings, message).text("group.only"))
            return
        user = _user(message)
        player = statistics.player_statistics(message.chat.id, user.id)
        chat = statistics.chat_statistics(message.chat.id)
        await message.answer(
            _group_translator(settings, message.chat.id).text(
                "stats.summary",
                games=player.games,
                wins=player.wins,
                survived=player.survived,
                group_games=chat.games,
                liberal_wins=chat.liberal_wins,
                fascist_wins=chat.fascist_wins,
            )
        )

    @router.message(Command("calltovote"))
    async def call_to_vote(message: Message) -> None:
        match = games.match(message.chat.id)
        translator = _translator(settings, message)
        if match is None or match.phase is not Phase.VOTE or match.votes is None:
            await message.answer(translator.text("stats.missing"))
            return
        players = ", ".join(
            f'<a href="tg://user?id={user_id}">{match.players[user_id].name}</a>'
            for user_id in match.alive_player_ids
            if user_id not in match.votes
        )
        await message.answer(translator.text("stats.reminder", players=players), parse_mode="HTML")

    @router.callback_query(GameCallback.filter(F.operation == "nominate"))
    async def nominate(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        match = _match_for_callback(games, callback_data)
        if match is None:
            await callback.answer()
            return
        try:
            match.nominate_chancellor(callback.from_user.id, int(callback_data.value))
        except ValueError:
            await callback.answer(
                _group_translator(settings, match.chat_id).text("error.unavailable"),
                show_alert=True,
            )
            return
        games.record_action(match.chat_id)
        games.save(match.chat_id)
        await callback.answer()
        await _remove_callback_keyboard(bot, callback)
        await _advance(bot, settings, games, match, statistics)

    @router.callback_query(GameCallback.filter(F.operation == "vote"))
    async def vote(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        match = _match_for_callback(games, callback_data)
        if match is None:
            await callback.answer()
            return
        try:
            result = match.vote(callback.from_user.id, callback_data.value == "yes")
        except ValueError:
            await callback.answer(
                _group_translator(settings, match.chat_id).text("error.unavailable"),
                show_alert=True,
            )
            return
        games.record_action(match.chat_id)
        games.save(match.chat_id)
        await callback.answer()
        await _remove_callback_keyboard(bot, callback)
        if result is ElectionResult.PENDING:
            await _refresh_vote_status(bot, settings, match)
            return
        await _complete_vote_status(bot, settings, match, result)
        if match.phase is Phase.FINISHED:
            await _finish(bot, settings, games, statistics, match)
        else:
            await _advance(bot, settings, games, match, statistics)

    @router.callback_query(GameCallback.filter(F.operation == "discard"))
    async def discard(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        await _choose_policy(
            games, settings, statistics, callback, callback_data, bot, president=True
        )

    @router.callback_query(GameCallback.filter(F.operation == "enact"))
    async def enact(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        await _choose_policy(
            games, settings, statistics, callback, callback_data, bot, president=False
        )

    @router.callback_query(GameCallback.filter(F.operation == "veto"))
    async def veto(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        match = _match_for_callback(games, callback_data)
        if match is None:
            await callback.answer()
            return
        try:
            if callback_data.value == "request":
                match.request_veto(callback.from_user.id)
            else:
                match.resolve_veto(callback.from_user.id, callback_data.value == "accept")
        except ValueError:
            await callback.answer(
                _group_translator(settings, match.chat_id).text("error.unavailable"),
                show_alert=True,
            )
            return
        games.record_action(match.chat_id)
        games.save(match.chat_id)
        await callback.answer()
        await _remove_callback_keyboard(bot, callback)
        await _advance(bot, settings, games, match, statistics)

    @router.callback_query(GameCallback.filter(F.operation == "action"))
    async def action(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        match = _match_for_callback(games, callback_data)
        if match is None:
            await callback.answer()
            return
        try:
            action_type = match.pending_action
            result = match.perform_action(callback.from_user.id, int(callback_data.value))
        except ValueError:
            await callback.answer(
                _group_translator(settings, match.chat_id).text("error.unavailable"),
                show_alert=True,
            )
            return
        games.record_action(match.chat_id)
        games.save(match.chat_id)
        await callback.answer()
        await _remove_callback_keyboard(bot, callback)
        translator = _group_translator(settings, match.chat_id)
        if result.party is not None and result.target_id is not None:
            user_translator = _user_translator(settings, callback.from_user)
            await bot.send_message(
                callback.from_user.id,
                user_translator.text(
                    "action.inspected",
                    name=match.players[result.target_id].name,
                    party=_label(user_translator, result.party),
                ),
            )
        elif result.target_id is not None and action_type is Action.EXECUTE:
            await bot.send_message(
                match.chat_id,
                translator.text(
                    "action.executed",
                    president=match.players[callback.from_user.id].name,
                    name=match.players[result.target_id].name,
                ),
            )
        elif result.target_id is not None and action_type is Action.SPECIAL_ELECTION:
            await bot.send_message(
                match.chat_id,
                translator.text(
                    "action.special_done",
                    president=match.players[callback.from_user.id].name,
                    name=match.players[result.target_id].name,
                ),
            )
        if match.phase is Phase.FINISHED:
            await _finish(bot, settings, games, statistics, match)
        else:
            await _advance(bot, settings, games, match, statistics)

    return router


async def _create_lobby(
    bot: Bot, games: GameStore, settings: SettingsStore, chat_id: int, user: User
) -> None:
    result = games.create_lobby(chat_id, user.id)
    translator = _group_translator(settings, chat_id)
    lobby = games.lobby(chat_id)
    if lobby is None:
        await bot.send_message(
            chat_id, translator.text("lobby.exists", count=0, total=10, players="—")
        )
        return
    key = "lobby.created" if result is CreateResult.CREATED else "lobby.exists"
    message = await bot.send_message(
        chat_id, lobby_text(translator, lobby, key), reply_markup=lobby_keyboard(translator, lobby)
    )
    if result is CreateResult.CREATED:
        lobby.message_id = message.message_id
        games.save(chat_id)


async def _join_lobby(
    bot: Bot, games: GameStore, settings: SettingsStore, chat_id: int, user: User
) -> JoinResult:
    translator = _group_translator(settings, chat_id)
    try:
        await bot.send_chat_action(user.id, "typing")
    except TelegramForbiddenError:
        await bot.send_message(chat_id, translator.text("join.private_chat"))
        return JoinResult.MISSING
    result = games.join(chat_id, Player(user.id, user.full_name, user.language_code))
    if result is JoinResult.JOINED:
        chat = await bot.get_chat(chat_id)
        await bot.send_message(
            user.id,
            _user_translator(settings, user).text(
                "lobby.joined_private", group_name=chat.title or str(chat_id)
            ),
        )
    return result


async def _refresh_lobby_message(
    bot: Bot,
    games: GameStore,
    settings: SettingsStore,
    chat_id: int,
    message_id: int | None = None,
) -> None:
    lobby = games.lobby(chat_id)
    if lobby is None:
        return
    target = lobby.message_id or message_id
    if target is None:
        return
    if lobby.message_id is None:
        lobby.message_id = target
        games.save(chat_id)
    translator = _group_translator(settings, chat_id)
    await bot.edit_message_text(
        chat_id=chat_id,
        message_id=target,
        text=lobby_text(translator, lobby),
        reply_markup=lobby_keyboard(translator, lobby),
    )


async def _start_game(
    bot: Bot,
    games: GameStore,
    settings: SettingsStore,
    statistics: StatisticsStore,
    chat_id: int,
    user: User,
) -> StartResult:
    lobby = games.lobby(chat_id)
    lobby_message_id = None if lobby is None else lobby.message_id
    result = games.start(chat_id, user.id, await _is_group_admin(bot, chat_id, user.id))
    translator = _group_translator(settings, chat_id)
    key = {
        StartResult.MISSING: "lobby.missing",
        StartResult.UNAUTHORIZED: "lobby.start_forbidden",
        StartResult.TOO_FEW_PLAYERS: "lobby.need_players",
    }.get(result)
    if key is not None:
        await bot.send_message(chat_id, translator.text(key))
        return result
    match = games.match(chat_id)
    assert match is not None
    if lobby_message_id is not None:
        await bot.edit_message_reply_markup(
            chat_id=chat_id, message_id=lobby_message_id, reply_markup=None
        )
    await bot.send_message(chat_id, translator.text("game.started", players=len(match.players)))
    await _inform_roles(bot, settings, match)
    await _advance(bot, settings, games, match, statistics)
    return result


async def _cancel_game(
    bot: Bot, games: GameStore, settings: SettingsStore, chat_id: int, user: User
) -> None:
    game = games.lobby(chat_id) or games.match(chat_id)
    translator = _group_translator(settings, chat_id)
    if game is None:
        await bot.send_message(chat_id, translator.text("lobby.missing"))
        return
    is_admin = await _is_group_admin(bot, chat_id, user.id)
    if not games.can_cancel(chat_id, user.id, is_admin):
        await bot.send_message(chat_id, translator.text("lobby.start_forbidden"))
        return
    lobby_message_id = game.message_id if isinstance(game, Lobby) else None
    games.cancel(chat_id)
    if lobby_message_id is not None:
        await bot.edit_message_reply_markup(
            chat_id=chat_id, message_id=lobby_message_id, reply_markup=None
        )
    await bot.send_message(chat_id, translator.text("game.cancelled"))


async def _send_private_home(
    bot: Bot,
    games: GameStore,
    settings: SettingsStore,
    user: User,
    *,
    callback: CallbackQuery | None = None,
) -> None:
    translator = _user_translator(settings, user)
    bot_user = await bot.get_me()
    assert bot_user.username is not None
    game = games.active_game_for_player(user.id)
    if game is None:
        text = translator.text("home.empty", name=user.full_name)
    else:
        chat = await bot.get_chat(game.chat_id)
        text = private_home_text(translator, user.full_name, game, chat.title or str(game.chat_id))
    keyboard = private_home_keyboard(
        translator,
        bot_user.username,
        can_leave=isinstance(game, Lobby) and game.initiator_id != user.id,
    )
    if callback is not None:
        await _edit_private_message(bot, callback, text, keyboard)
    else:
        await bot.send_message(user.id, text, reply_markup=keyboard)


async def _edit_private_message(
    bot: Bot,
    callback: CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup,
) -> None:
    """Replace the current private panel instead of adding chat noise."""
    if isinstance(callback.message, Message):
        await bot.edit_message_text(
            chat_id=callback.from_user.id,
            message_id=callback.message.message_id,
            text=text,
            reply_markup=reply_markup,
        )


def _join_result_key(result: JoinResult) -> str:
    return {
        JoinResult.JOINED: "lobby.joined",
        JoinResult.ALREADY_JOINED: "lobby.already_joined",
        JoinResult.IN_OTHER_GAME: "lobby.other_game",
        JoinResult.FULL: "lobby.full",
        JoinResult.STARTED: "lobby.started",
        JoinResult.MISSING: "lobby.missing",
    }[result]


def _leave_result_key(result: LeaveResult) -> str:
    return {
        LeaveResult.LEFT: "lobby.left",
        LeaveResult.CREATOR: "lobby.leave_creator",
        LeaveResult.NOT_JOINED: "lobby.not_joined",
        LeaveResult.STARTED: "lobby.leave_unavailable",
        LeaveResult.MISSING: "lobby.missing",
    }[result]


async def _choose_policy(
    games: GameStore,
    settings: SettingsStore,
    statistics: StatisticsStore,
    callback: CallbackQuery,
    callback_data: GameCallback,
    bot: Bot,
    president: bool,
) -> None:
    match = _match_for_callback(games, callback_data)
    if match is None:
        await callback.answer()
        return
    try:
        policy = Policy(callback_data.value)
        if president:
            match.discard_policy(callback.from_user.id, policy)
        else:
            match.enact_policy(callback.from_user.id, policy)
    except ValueError:
        await callback.answer(
            _group_translator(settings, match.chat_id).text("error.unavailable"), show_alert=True
        )
        return
    games.record_action(match.chat_id)
    games.save(match.chat_id)
    await callback.answer()
    await _remove_callback_keyboard(bot, callback)
    await bot.send_message(
        match.chat_id,
        _group_translator(settings, match.chat_id).text(
            "policy.enacted", policy=_label(_group_translator(settings, match.chat_id), policy)
        ),
    )
    if match.phase is Phase.FINISHED:
        await _finish(bot, settings, games, statistics, match)
    else:
        await _advance(bot, settings, games, match, statistics)


async def _advance(
    bot: Bot,
    settings: SettingsStore,
    games: GameStore,
    match: Match,
    statistics: StatisticsStore | None = None,
) -> None:
    translator = _group_translator(settings, match.chat_id)
    await clear_prompt_keyboards(bot, match)
    match.begin_turn()
    while True:
        phase = match.phase
        actions = perform_development_actions(match)
        for action in actions:
            settings.append_development_action(match.chat_id, action)
        if not actions:
            break
        games.record_action(match.chat_id)
        games.save(match.chat_id)
        if match.phase is Phase.FINISHED:
            await _report_development_actions(bot, settings, match)
            if statistics is not None:
                await _finish(bot, settings, games, statistics, match)
            return
        if match.phase is phase:
            break
        match.begin_turn()
    if match.phase is Phase.NOMINATE_CHANCELLOR:
        assert match.president_id is not None
        president = match.players[match.president_id]
        await bot.send_message(
            match.chat_id,
            _with_status(
                translator, match, translator.text("round.nominate", president=president.name)
            ),
        )
        prompt = await bot.send_message(
            president.user_id,
            _turn_text(settings, match, president, "round.choose_chancellor"),
            reply_markup=_player_keyboard("nominate", match, match._eligible_chancellors()),
        )
        match.prompt_message_ids[president.user_id] = prompt.message_id
        match.prompt_texts[president.user_id] = prompt.text or ""
    elif match.phase is Phase.VOTE:
        assert match.president_id is not None and match.nominated_chancellor_id is not None
        president = match.players[match.president_id]
        chancellor = match.players[match.nominated_chancellor_id]
        vote_status = await bot.send_message(
            match.chat_id,
            _vote_status_text(settings, match, president.name, chancellor.name),
        )
        match.prompt_message_ids[match.chat_id] = vote_status.message_id
        match.prompt_texts[match.chat_id] = vote_status.text or ""
        for user_id in match.alive_player_ids:
            if is_development_player(user_id) or user_id in (match.votes or {}):
                continue
            prompt = await bot.send_message(
                user_id,
                _turn_text(
                    settings,
                    match,
                    match.players[user_id],
                    "vote.prompt",
                    president=president.name,
                    chancellor=chancellor.name,
                ),
                reply_markup=_vote_keyboard(
                    _user_translator_for_player(settings, match.players[user_id]), match
                ),
            )
            match.prompt_message_ids[user_id] = prompt.message_id
            match.prompt_texts[user_id] = prompt.text or ""
    elif match.phase is Phase.PRESIDENT_DISCARD:
        assert match.president_id is not None
        prompt = await bot.send_message(
            match.president_id,
            _turn_text(settings, match, match.players[match.president_id], "policy.discard"),
            reply_markup=_policy_keyboard(
                "discard",
                match,
                _user_translator_for_player(settings, match.players[match.president_id]),
            ),
        )
        match.prompt_message_ids[match.president_id] = prompt.message_id
        match.prompt_texts[match.president_id] = prompt.text or ""
    elif match.phase is Phase.CHANCELLOR_ENACT:
        assert match.chancellor_id is not None
        prompt = await bot.send_message(
            match.chancellor_id,
            _turn_text(settings, match, match.players[match.chancellor_id], "policy.enact"),
            reply_markup=_policy_keyboard(
                "enact",
                match,
                _user_translator_for_player(settings, match.players[match.chancellor_id]),
            ),
        )
        match.prompt_message_ids[match.chancellor_id] = prompt.message_id
        match.prompt_texts[match.chancellor_id] = prompt.text or ""
    elif match.phase is Phase.VETO:
        assert match.president_id is not None
        builder = InlineKeyboardBuilder()
        builder.button(
            text=translator.text("veto.accept"),
            callback_data=GameCallback(chat_id=match.chat_id, operation="veto", value="accept"),
        )
        builder.button(
            text=translator.text("veto.reject"),
            callback_data=GameCallback(chat_id=match.chat_id, operation="veto", value="reject"),
        )
        prompt = await bot.send_message(
            match.president_id,
            _turn_text(settings, match, match.players[match.president_id], "veto.prompt"),
            reply_markup=builder.as_markup(),
        )
        match.prompt_message_ids[match.president_id] = prompt.message_id
        match.prompt_texts[match.president_id] = prompt.text or ""
    elif match.phase is Phase.EXECUTIVE_ACTION:
        await _prompt_action(bot, settings, games, match, statistics)
    games.save(match.chat_id)
    await _report_development_actions(bot, settings, match)


async def _prompt_action(
    bot: Bot,
    settings: SettingsStore,
    games: GameStore,
    match: Match,
    statistics: StatisticsStore | None,
) -> None:
    assert match.president_id is not None and match.pending_action is not None
    president = match.players[match.president_id]
    translator = _user_translator_for_player(settings, president)
    if match.pending_action is Action.PEEK:
        result = match.perform_action(president.user_id)
        games.save(match.chat_id)
        await bot.send_message(
            president.user_id,
            translator.text(
                "action.peek",
                policies=", ".join(_label(translator, policy) for policy in result.policies),
            ),
        )
        await _advance(bot, settings, games, match, statistics)
        return
    key = {
        Action.INSPECT: "action.inspect",
        Action.EXECUTE: "action.execute",
        Action.SPECIAL_ELECTION: "action.special",
    }[match.pending_action]
    targets = [user_id for user_id in match.alive_player_ids if user_id != president.user_id]
    prompt = await bot.send_message(
        president.user_id,
        _turn_text(settings, match, president, key),
        reply_markup=_player_keyboard("action", match, targets),
    )
    match.prompt_message_ids[president.user_id] = prompt.message_id
    match.prompt_texts[president.user_id] = prompt.text or ""
    games.save(match.chat_id)


def _player_keyboard(operation: str, match: Match, user_ids: list[int]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for user_id in user_ids:
        builder.button(
            text=match.players[user_id].name,
            callback_data=GameCallback(
                chat_id=match.chat_id, operation=operation, value=str(user_id)
            ),
        )
    builder.adjust(1)
    return builder.as_markup()


def _vote_keyboard(translator: Translator, match: Match) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text=translator.text("vote.yes"),
        callback_data=GameCallback(chat_id=match.chat_id, operation="vote", value="yes"),
    )
    builder.button(
        text=translator.text("vote.no"),
        callback_data=GameCallback(chat_id=match.chat_id, operation="vote", value="no"),
    )
    builder.adjust(2)
    return builder.as_markup()


def _policy_keyboard(operation: str, match: Match, translator: Translator) -> InlineKeyboardMarkup:
    assert match.drawn_policies is not None
    builder = InlineKeyboardBuilder()
    for policy in match.drawn_policies:
        builder.button(
            text=_label(translator, policy),
            callback_data=GameCallback(
                chat_id=match.chat_id, operation=operation, value=policy.value
            ),
        )
    if operation == "enact" and match.fascist_policies >= 5:
        builder.button(
            text=translator.text("policy.veto"),
            callback_data=GameCallback(chat_id=match.chat_id, operation="veto", value="request"),
        )
    builder.adjust(1)
    return builder.as_markup()


def _board(translator: Translator, match: Match) -> str:
    order = " → ".join(match.players[user_id].name for user_id in match.turn_order)
    return translator.text(
        "board",
        liberal=match.liberal_policies,
        fascist=match.fascist_policies,
        failed=match.failed_elections,
        order=order,
        remaining=len(match.policy_deck),
    )


def _with_status(translator: Translator, match: Match, text: str) -> str:
    return f"{status_text(translator, match)}\n\n{text}"


def _turn_text(
    settings: SettingsStore,
    match: Match,
    player: GamePlayer,
    key: str,
    **kwargs: object,
) -> str:
    translator = _user_translator_for_player(settings, player)
    timeout = settings.chat_timeout_minutes(match.chat_id)
    return f"{_with_status(translator, match, translator.text(key, **kwargs))}\n\n⏳ {timeout}:00"


def _vote_status_text(
    settings: SettingsStore, match: Match, president_name: str, chancellor_name: str
) -> str:
    translator = _group_translator(settings, match.chat_id)
    assert match.votes is not None
    body = translator.text("round.nominated", president=president_name, chancellor=chancellor_name)
    progress = translator.text(
        "stats.votes", count=len(match.votes), total=len(match.alive_player_ids)
    )
    timeout = settings.chat_timeout_minutes(match.chat_id)
    return f"{_with_status(translator, match, body)}\n\n{progress}\n\n⏳ {timeout}:00"


async def _refresh_vote_status(bot: Bot, settings: SettingsStore, match: Match) -> None:
    message_id = match.prompt_message_ids.get(match.chat_id)
    original = match.prompt_texts.get(match.chat_id)
    if message_id is None or original is None or match.votes is None:
        return
    translator = _group_translator(settings, match.chat_id)
    base = "\n\n".join(original.split("\n\n")[:-2])
    progress = translator.text(
        "stats.votes", count=len(match.votes), total=len(match.alive_player_ids)
    )
    timeout = settings.chat_timeout_minutes(match.chat_id)
    text = f"{base}\n\n{progress}\n\n⏳ {timeout}:00"
    match.prompt_texts[match.chat_id] = text
    await bot.edit_message_text(chat_id=match.chat_id, message_id=message_id, text=text)


async def _complete_vote_status(
    bot: Bot, settings: SettingsStore, match: Match, result: ElectionResult
) -> None:
    message_id = match.prompt_message_ids.get(match.chat_id)
    original = match.prompt_texts.get(match.chat_id)
    if message_id is None:
        return
    text = completed_vote_text(
        _group_translator(settings, match.chat_id), match, result, base_text=original
    )
    match.prompt_texts[match.chat_id] = text
    await bot.edit_message_text(
        chat_id=match.chat_id, message_id=message_id, text=text, reply_markup=None
    )


async def _inform_roles(bot: Bot, settings: SettingsStore, match: Match) -> None:
    fascists = [player for player in match.players.values() if player.role is Role.FASCIST]
    fascist_leader = next(
        player for player in match.players.values() if player.role is Role.FASCIST_LEADER
    )
    for player in match.players.values():
        if is_development_player(player.user_id):
            continue
        translator = _user_translator_for_player(settings, player)
        await bot.send_message(
            player.user_id,
            translator.text(
                "game.role",
                role=_label(translator, player.role),
                party=_label(translator, player.party),
            ),
        )
        if player.role is Role.FASCIST:
            names = ", ".join(
                fascist.name for fascist in fascists if fascist.user_id != player.user_id
            )
            await bot.send_message(
                player.user_id,
                translator.text("game.fascists", names=names or "-", leader=fascist_leader.name),
            )
        elif player.role is Role.FASCIST_LEADER and len(match.players) <= 6:
            await bot.send_message(
                player.user_id, translator.text("game.leader_fascist", name=fascists[0].name)
            )


async def _announce_winner(bot: Bot, settings: SettingsStore, match: Match) -> None:
    translator = _group_translator(settings, match.chat_id)
    assert match.winner_party is not None
    roles = "\n".join(
        translator.text(
            "roles",
            name=player.name,
            role=_label(translator, player.role),
            dead=translator.text("dead") if not player.alive else "",
        )
        for player in match.players.values()
    )
    await bot.send_message(
        match.chat_id,
        translator.text(f"game.over.{match.winner_party.value}", roles=roles),
    )


async def _finish(
    bot: Bot, settings: SettingsStore, games: GameStore, statistics: StatisticsStore, match: Match
) -> None:
    """Announce and discard a completed match."""
    statistics.record(match)
    await _announce_winner(bot, settings, match)
    games.cancel(match.chat_id)


async def _report_development_actions(bot: Bot, settings: SettingsStore, match: Match) -> None:
    report = settings.take_development_actions(match.chat_id)
    if report is None:
        return
    translator = Translator(settings.user_language(report.user_id) or DEFAULT_LANGUAGE)
    try:
        await bot.send_message(
            report.user_id,
            translator.text("dev.actions", actions=report.actions),
        )
    except TelegramForbiddenError:
        pass


def _is_group(message: Message) -> bool:
    return message.chat.type in {ChatType.GROUP, ChatType.SUPERGROUP}


def _user(message: Message) -> User:
    assert message.from_user is not None
    return message.from_user


def _user_id(message: Message) -> int:
    return _user(message).id


def _translator(settings: SettingsStore, message: Message) -> Translator:
    if _is_group(message):
        return _group_translator(settings, message.chat.id)
    return _user_translator(settings, _user(message))


def _group_translator(settings: SettingsStore, chat_id: int) -> Translator:
    return Translator(settings.chat_language(chat_id) or DEFAULT_LANGUAGE)


def _user_translator(settings: SettingsStore, user: User) -> Translator:
    return Translator(settings.user_language(user.id) or user.language_code or DEFAULT_LANGUAGE)


def _user_translator_for_player(settings: SettingsStore, player: GamePlayer) -> Translator:
    return Translator(
        settings.user_language(player.user_id) or player.language_code or DEFAULT_LANGUAGE
    )


def _label(translator: Translator, value: Role | Policy) -> str:
    if isinstance(value, Policy):
        return translator.text(f"label.policy.{value.value}")
    return translator.text(f"label.{value.value}")


def _match_for_callback(games: GameStore, callback_data: GameCallback) -> Match | None:
    return games.match(callback_data.chat_id)


def _group_callback_message(callback: CallbackQuery, callback_data: GameCallback) -> Message | None:
    message = callback.message
    if (
        not isinstance(message, Message)
        or not _is_group(message)
        or message.chat.id != callback_data.chat_id
    ):
        return None
    return message


async def _remove_callback_keyboard(bot: Bot, callback: CallbackQuery) -> None:
    message = callback.message
    if isinstance(message, Message):
        await bot.edit_message_reply_markup(
            chat_id=message.chat.id,
            message_id=message.message_id,
            reply_markup=None,
        )


async def _is_group_admin(bot: Bot, chat_id: int, user_id: int) -> bool:
    member = await bot.get_chat_member(chat_id, user_id)
    return member.status in {ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR}
