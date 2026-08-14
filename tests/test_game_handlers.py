from random import Random

from aiogram.enums import ChatType

from secret_blue import game_handlers
from secret_blue.domain import Lobby, Player
from secret_blue.game_handlers import GameCallback, HomeCallback, create_game_router
from secret_blue.game_store import GameStore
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
from secret_blue.i18n import Translator
from secret_blue.settings_store import SettingsStore
from secret_blue.statistics_store import StatisticsStore


def test_game_router_can_be_constructed(tmp_path):
    database_path = tmp_path / "bot.db"
    router = create_game_router(
        GameStore(Random(7)), SettingsStore(database_path), StatisticsStore(database_path)
    )

    assert router.name == "game"


def test_game_callback_keeps_the_group_match_identity_for_private_messages():
    callback = GameCallback(chat_id=-100, operation="vote", value="yes")

    assert GameCallback.unpack(callback.pack()).chat_id == -100


def test_start_game_keeps_the_legacy_command_as_an_alias():
    assert game_handlers.START_GAME_COMMANDS == ("start_game", "startgame")


def test_help_key_depends_on_chat_type():
    assert game_handlers.help_key(ChatType.PRIVATE) == "help.private"
    assert game_handlers.help_key(ChatType.GROUP) == "help.group"


def test_devfill_player_count_parses_optional_non_negative_argument():
    assert game_handlers.devfill_player_count("/devfill") is None
    assert game_handlers.devfill_player_count("/devfill 2") == 2
    assert game_handlers.devfill_player_count("/devfill@secret_blue_bot 6") == 6
    assert game_handlers.devfill_player_count("/devfill -1") == 0
    assert game_handlers.devfill_player_count("/devfill many") == 0


def test_group_start_menu_offers_creation_and_settings():
    keyboard = main_menu_keyboard(Translator("en"), -100)

    assert [button.text for row in keyboard.inline_keyboard for button in row] == [
        "Create game",
        "⚙️ Group settings",
    ]


def test_lobby_panel_lists_players_and_primary_actions():
    lobby = Lobby(-100, 1, players={1: Player(1, "Ada"), 2: Player(2, "Grace")})

    assert "2/10" in lobby_text(Translator("en"), lobby)
    assert "Ada, Grace" in lobby_text(Translator("en"), lobby)
    operations = [
        GameCallback.unpack(button.callback_data).operation
        for row in lobby_keyboard(Translator("en"), lobby).inline_keyboard
        for button in row
        if button.callback_data
    ]
    assert operations == ["lobby_join", "lobby_start", "lobby_cancel"]


def test_private_home_has_contextual_leave_button():
    keyboard = private_home_keyboard(Translator("en"), "secret_blue_bot", can_leave=True)
    callbacks = [
        HomeCallback.unpack(button.callback_data).operation
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data and button.callback_data.startswith("home:")
    ]

    assert callbacks == ["rules", "symbols", "language", "stats", "leave"]


def test_profile_back_keyboard_returns_to_home():
    keyboard = game_handlers.profile_back_keyboard(Translator("en"))

    button = keyboard.inline_keyboard[0][0]
    assert button.text == "← Back"
    assert HomeCallback.unpack(button.callback_data).operation == "back"


def test_group_settings_marks_selected_timeout():
    keyboard = group_settings_keyboard(Translator("en"), -100, 5)
    labels = [button.text for row in keyboard.inline_keyboard for button in row]

    assert "✅ 5 min" in labels


def test_private_home_describes_active_lobby():
    lobby = Lobby(-100, 1, players={1: Player(1, "Ada")})

    text = private_home_text(Translator("en"), "Ada", lobby, "Game Night")

    assert "Game Night" in text
    assert "1/10" in text


def test_status_header_contains_board_and_round_context():
    store = GameStore(Random(7))
    store.create_lobby(-1, 1)
    for user_id in range(1, 6):
        store.join(-1, Player(user_id, str(user_id)))
    store.start(-1, 1, False)
    match = store.match(-1)
    assert match is not None

    text = status_text(Translator("en"), match)

    assert "Round 1" in text
    assert "0/5" in text
    assert "0/6" in text
    assert "0/3" in text


def test_completed_vote_text_contains_progress_and_one_result():
    store = GameStore(Random(7))
    store.create_lobby(-1, 1)
    for user_id in range(1, 6):
        store.join(-1, Player(user_id, str(user_id)))
    store.start(-1, 1, False)
    match = store.match(-1)
    assert match is not None and match.president_id is not None
    candidate = match._eligible_chancellors()[0]
    match.nominate_chancellor(match.president_id, candidate)
    for user_id in match.alive_player_ids:
        result = match.vote(user_id, True)

    text = completed_vote_text(Translator("en"), match, result)

    assert "Votes received: 5/5" in text
    assert text.endswith("The election passed.")


def test_winner_messages_are_natural_team_phrases():
    assert Translator("en").text("game.over.liberal", roles="Ada: Liberal") == (
        "Game over: Liberals win.\n\nAda: Liberal"
    )
    assert Translator("ru").text("game.over.fascist", roles="Ада: Фашист") == (
        "Игра окончена: победили фашисты.\n\nАда: Фашист"
    )
