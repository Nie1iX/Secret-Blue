from random import Random

from secret_blue.domain import JoinResult, LeaveResult, Player, StartResult
from secret_blue.game_store import CreateResult, GameStore


def test_store_moves_a_valid_lobby_into_a_match():
    store = GameStore(Random(7))

    assert store.create_lobby(chat_id=-1, initiator_id=1) is CreateResult.CREATED
    for user_id in range(1, 6):
        assert store.join(-1, Player(user_id, str(user_id))) is JoinResult.JOINED

    assert store.start(-1, actor_id=1, is_admin=False) is StartResult.STARTED
    assert store.lobby(-1) is None
    assert store.match(-1) is not None


def test_store_prevents_a_player_joining_two_games_and_finds_active_game():
    store = GameStore(Random(7))
    store.create_lobby(-1, 1)
    store.create_lobby(-2, 2)
    assert store.join(-1, Player(3, "Ada")) is JoinResult.JOINED

    assert store.join(-2, Player(3, "Ada")) is JoinResult.IN_OTHER_GAME
    assert store.active_game_for_player(3) is store.lobby(-1)
    assert store.leave(-1, 3) is LeaveResult.LEFT
    assert store.active_game_for_player(3) is None
