"""aiogram handlers for the Secret Blue game lifecycle."""

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus, ChatType
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import Command
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, User
from aiogram.utils.keyboard import InlineKeyboardBuilder

from secret_blue.domain import JoinResult, Player, StartResult
from secret_blue.game import Action, ElectionResult, GamePlayer, Match, Phase, Policy, Role
from secret_blue.game_store import CreateResult, GameStore
from secret_blue.i18n import DEFAULT_LANGUAGE, Translator
from secret_blue.settings_store import SettingsStore
from secret_blue.statistics_store import StatisticsStore


class GameCallback(CallbackData, prefix="game"):
    """Callback payload for game actions."""

    chat_id: int
    operation: str
    value: str


def create_game_router(games: GameStore, settings: SettingsStore, statistics: StatisticsStore) -> Router:
    """Create command and callback handlers for the game engine."""
    router = Router(name="game")

    @router.message(Command("start"))
    async def start(message: Message) -> None:
        await message.answer(_translator(settings, message).text("start.description"))

    @router.message(Command("help"))
    async def help_command(message: Message) -> None:
        await message.answer(_translator(settings, message).text("help.commands"))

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
    async def new_game(message: Message) -> None:
        if not _is_group(message):
            await message.answer(_translator(settings, message).text("group.only"))
            return
        result = games.create_lobby(message.chat.id, _user_id(message))
        translator = _translator(settings, message)
        await message.answer(translator.text("lobby.created" if result is CreateResult.CREATED else "lobby.exists"))

    @router.message(Command("join"))
    async def join(message: Message, bot: Bot) -> None:
        if not _is_group(message):
            await message.answer(_translator(settings, message).text("group.only"))
            return
        user = _user(message)
        translator = _translator(settings, message)
        if games.lobby(message.chat.id) is not None:
            try:
                await bot.send_message(user.id, _user_translator(settings, user).text("start.description"))
            except TelegramForbiddenError:
                await message.answer(translator.text("join.private_chat"))
                return
        result = games.join(message.chat.id, Player(user.id, user.full_name))
        keys = {
            JoinResult.JOINED: "lobby.joined",
            JoinResult.ALREADY_JOINED: "lobby.already_joined",
            JoinResult.FULL: "lobby.full",
            JoinResult.STARTED: "lobby.started",
            JoinResult.MISSING: "lobby.missing",
        }
        if result is JoinResult.JOINED:
            await message.answer(translator.text(keys[result], name=user.full_name))
            return
        await message.answer(translator.text(keys[result]))

    @router.message(Command("startgame"))
    async def start_game(message: Message, bot: Bot) -> None:
        if not _is_group(message):
            await message.answer(_translator(settings, message).text("group.only"))
            return
        user = _user(message)
        result = games.start(message.chat.id, user.id, await _is_group_admin(bot, message.chat.id, user.id))
        translator = _translator(settings, message)
        key = {
            StartResult.MISSING: "lobby.missing",
            StartResult.UNAUTHORIZED: "lobby.start_forbidden",
            StartResult.TOO_FEW_PLAYERS: "lobby.need_players",
        }.get(result)
        if key is not None:
            await message.answer(translator.text(key))
            return
        match = games.match(message.chat.id)
        assert match is not None
        await message.answer(translator.text("game.started", players=len(match.players)))
        await _inform_roles(bot, settings, match)
        await _advance(bot, settings, games, match)

    @router.message(Command("cancelgame"))
    async def cancel_game(message: Message, bot: Bot) -> None:
        if not _is_group(message):
            await message.answer(_translator(settings, message).text("group.only"))
            return
        lobby = games.lobby(message.chat.id)
        match = games.match(message.chat.id)
        user = _user(message)
        initiator_id = lobby.initiator_id if lobby is not None else None
        if initiator_id is None and match is not None:
            initiator_id = match.initiator_id
        if initiator_id is None:
            await message.answer(_translator(settings, message).text("lobby.missing"))
            return
        if user.id != initiator_id and not await _is_group_admin(bot, message.chat.id, user.id):
            await message.answer(_translator(settings, message).text("lobby.start_forbidden"))
            return
        games.cancel(message.chat.id)
        await message.answer(_translator(settings, message).text("game.cancelled"))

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
        await message.answer(translator.text("stats.votes", count=len(match.votes), total=len(match.alive_player_ids)))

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
            await callback.answer(_group_translator(settings, match.chat_id).text("error.unavailable"), show_alert=True)
            return
        games.save(match.chat_id)
        await callback.answer()
        await _advance(bot, settings, games, match)

    @router.callback_query(GameCallback.filter(F.operation == "vote"))
    async def vote(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        match = _match_for_callback(games, callback_data)
        if match is None:
            await callback.answer()
            return
        try:
            result = match.vote(callback.from_user.id, callback_data.value == "yes")
        except ValueError:
            await callback.answer(_group_translator(settings, match.chat_id).text("error.unavailable"), show_alert=True)
            return
        games.save(match.chat_id)
        await callback.answer()
        if result is ElectionResult.PENDING:
            return
        translator = _group_translator(settings, match.chat_id)
        await bot.send_message(match.chat_id, translator.text("vote.passed" if result is ElectionResult.PASSED else "vote.failed"))
        if match.phase is Phase.FINISHED:
            await _finish(bot, settings, games, statistics, match)
        else:
            await _advance(bot, settings, games, match)

    @router.callback_query(GameCallback.filter(F.operation == "discard"))
    async def discard(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        await _choose_policy(games, settings, statistics, callback, callback_data, bot, president=True)

    @router.callback_query(GameCallback.filter(F.operation == "enact"))
    async def enact(callback: CallbackQuery, callback_data: GameCallback, bot: Bot) -> None:
        await _choose_policy(games, settings, statistics, callback, callback_data, bot, president=False)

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
            await callback.answer(_group_translator(settings, match.chat_id).text("error.unavailable"), show_alert=True)
            return
        games.save(match.chat_id)
        await callback.answer()
        await _advance(bot, settings, games, match)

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
            await callback.answer(_group_translator(settings, match.chat_id).text("error.unavailable"), show_alert=True)
            return
        games.save(match.chat_id)
        await callback.answer()
        translator = _group_translator(settings, match.chat_id)
        if result.party is not None and result.target_id is not None:
            user_translator = _user_translator(settings, callback.from_user)
            await bot.send_message(
                callback.from_user.id,
                user_translator.text(
                    "action.inspected", name=match.players[result.target_id].name, party=_label(user_translator, result.party)
                ),
            )
        elif result.target_id is not None and action_type is Action.EXECUTE:
            await bot.send_message(
                match.chat_id,
                translator.text("action.executed", president=match.players[callback.from_user.id].name, name=match.players[result.target_id].name),
            )
        elif result.target_id is not None and action_type is Action.SPECIAL_ELECTION:
            await bot.send_message(
                match.chat_id,
                translator.text("action.special_done", president=match.players[callback.from_user.id].name, name=match.players[result.target_id].name),
            )
        if match.phase is Phase.FINISHED:
            await _finish(bot, settings, games, statistics, match)
        else:
            await _advance(bot, settings, games, match)

    return router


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
        await callback.answer(_group_translator(settings, match.chat_id).text("error.unavailable"), show_alert=True)
        return
    games.save(match.chat_id)
    await callback.answer()
    await bot.send_message(
        match.chat_id,
        _group_translator(settings, match.chat_id).text("policy.enacted", policy=_label(_group_translator(settings, match.chat_id), policy)),
    )
    if match.phase is Phase.FINISHED:
        await _finish(bot, settings, games, statistics, match)
    else:
        await _advance(bot, settings, games, match)


async def _advance(bot: Bot, settings: SettingsStore, games: GameStore, match: Match) -> None:
    translator = _group_translator(settings, match.chat_id)
    if match.phase is Phase.NOMINATE_CHANCELLOR:
        assert match.president_id is not None
        president = match.players[match.president_id]
        await bot.send_message(match.chat_id, translator.text("round.nominate", president=president.name))
        await bot.send_message(
            president.user_id,
            _user_translator_for_player(settings, president).text("round.choose_chancellor"),
            reply_markup=_player_keyboard("nominate", match, match._eligible_chancellors()),
        )
    elif match.phase is Phase.VOTE:
        assert match.president_id is not None and match.nominated_chancellor_id is not None
        president = match.players[match.president_id]
        chancellor = match.players[match.nominated_chancellor_id]
        await bot.send_message(match.chat_id, translator.text("round.nominated", president=president.name, chancellor=chancellor.name))
        for user_id in match.alive_player_ids:
            await bot.send_message(
                user_id,
                _user_translator_for_player(settings, match.players[user_id]).text("vote.prompt", president=president.name, chancellor=chancellor.name),
                reply_markup=_vote_keyboard(_user_translator_for_player(settings, match.players[user_id]), match),
            )
    elif match.phase is Phase.PRESIDENT_DISCARD:
        assert match.president_id is not None
        await bot.send_message(
            match.president_id,
            _user_translator_for_player(settings, match.players[match.president_id]).text("policy.discard"),
            reply_markup=_policy_keyboard("discard", match, _user_translator_for_player(settings, match.players[match.president_id])),
        )
    elif match.phase is Phase.CHANCELLOR_ENACT:
        assert match.chancellor_id is not None
        await bot.send_message(
            match.chancellor_id,
            _user_translator_for_player(settings, match.players[match.chancellor_id]).text("policy.enact"),
            reply_markup=_policy_keyboard("enact", match, _user_translator_for_player(settings, match.players[match.chancellor_id])),
        )
    elif match.phase is Phase.VETO:
        assert match.president_id is not None
        builder = InlineKeyboardBuilder()
        builder.button(text=translator.text("veto.accept"), callback_data=GameCallback(chat_id=match.chat_id, operation="veto", value="accept"))
        builder.button(text=translator.text("veto.reject"), callback_data=GameCallback(chat_id=match.chat_id, operation="veto", value="reject"))
        await bot.send_message(match.president_id, _user_translator_for_player(settings, match.players[match.president_id]).text("veto.prompt"), reply_markup=builder.as_markup())
    elif match.phase is Phase.EXECUTIVE_ACTION:
        await _prompt_action(bot, settings, games, match)


async def _prompt_action(bot: Bot, settings: SettingsStore, games: GameStore, match: Match) -> None:
    assert match.president_id is not None and match.pending_action is not None
    president = match.players[match.president_id]
    translator = _user_translator_for_player(settings, president)
    if match.pending_action is Action.PEEK:
        result = match.perform_action(president.user_id)
        games.save(match.chat_id)
        await bot.send_message(president.user_id, translator.text("action.peek", policies=", ".join(_label(translator, policy) for policy in result.policies)))
        await _advance(bot, settings, games, match)
        return
    key = {
        Action.INSPECT: "action.inspect",
        Action.EXECUTE: "action.execute",
        Action.SPECIAL_ELECTION: "action.special",
    }[match.pending_action]
    targets = [user_id for user_id in match.alive_player_ids if user_id != president.user_id]
    await bot.send_message(president.user_id, translator.text(key), reply_markup=_player_keyboard("action", match, targets))


def _player_keyboard(operation: str, match: Match, user_ids: list[int]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for user_id in user_ids:
        builder.button(text=match.players[user_id].name, callback_data=GameCallback(chat_id=match.chat_id, operation=operation, value=str(user_id)))
    builder.adjust(1)
    return builder.as_markup()


def _vote_keyboard(translator: Translator, match: Match) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=translator.text("vote.yes"), callback_data=GameCallback(chat_id=match.chat_id, operation="vote", value="yes"))
    builder.button(text=translator.text("vote.no"), callback_data=GameCallback(chat_id=match.chat_id, operation="vote", value="no"))
    builder.adjust(2)
    return builder.as_markup()


def _policy_keyboard(operation: str, match: Match, translator: Translator) -> InlineKeyboardMarkup:
    assert match.drawn_policies is not None
    builder = InlineKeyboardBuilder()
    for policy in match.drawn_policies:
        builder.button(text=_label(translator, policy), callback_data=GameCallback(chat_id=match.chat_id, operation=operation, value=policy.value))
    if operation == "enact" and match.fascist_policies >= 5:
        builder.button(text=translator.text("policy.veto"), callback_data=GameCallback(chat_id=match.chat_id, operation="veto", value="request"))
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


async def _inform_roles(bot: Bot, settings: SettingsStore, match: Match) -> None:
    fascists = [player for player in match.players.values() if player.role is Role.FASCIST]
    blue = next(player for player in match.players.values() if player.role is Role.BLUE)
    for player in match.players.values():
        translator = _user_translator_for_player(settings, player)
        await bot.send_message(player.user_id, translator.text("game.role", role=_label(translator, player.role), party=_label(translator, player.party)))
        if player.role is Role.FASCIST:
            names = ", ".join(fascist.name for fascist in fascists if fascist.user_id != player.user_id)
            await bot.send_message(player.user_id, translator.text("game.fascists", names=names or "-", blue=blue.name))
        elif player.role is Role.BLUE and len(match.players) <= 6:
            await bot.send_message(player.user_id, translator.text("game.blue_fascist", name=fascists[0].name))


async def _announce_winner(bot: Bot, settings: SettingsStore, match: Match) -> None:
    translator = _group_translator(settings, match.chat_id)
    assert match.winner_party is not None
    roles = "\n".join(
        translator.text("roles", name=player.name, role=_label(translator, player.role), dead=translator.text("dead") if not player.alive else "")
        for player in match.players.values()
    )
    await bot.send_message(match.chat_id, translator.text("game.over", winner=_label(translator, match.winner_party), roles=roles))


async def _finish(bot: Bot, settings: SettingsStore, games: GameStore, statistics: StatisticsStore, match: Match) -> None:
    """Announce and discard a completed match."""
    statistics.record(match)
    await _announce_winner(bot, settings, match)
    games.cancel(match.chat_id)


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
    return Translator(settings.user_language(player.user_id) or DEFAULT_LANGUAGE)


def _label(translator: Translator, value: Role | Policy) -> str:
    if isinstance(value, Policy):
        return translator.text(f"label.policy.{value.value}")
    return translator.text(f"label.{value.value}")


def _match_for_callback(games: GameStore, callback_data: GameCallback) -> Match | None:
    return games.match(callback_data.chat_id)


async def _is_group_admin(bot: Bot, chat_id: int, user_id: int) -> bool:
    member = await bot.get_chat_member(chat_id, user_id)
    return member.status in {ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR}
