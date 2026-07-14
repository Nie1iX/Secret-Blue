from random import Random

from secret_blue.game_handlers import GameCallback, create_game_router
from secret_blue.game_store import GameStore
from secret_blue.settings_store import SettingsStore


def test_game_router_can_be_constructed(tmp_path):
    router = create_game_router(GameStore(Random(7)), SettingsStore(tmp_path / "bot.db"))

    assert router.name == "game"


def test_game_callback_keeps_the_group_match_identity_for_private_messages():
    callback = GameCallback(chat_id=-100, operation="vote", value="yes")

    assert GameCallback.unpack(callback.pack()).chat_id == -100
