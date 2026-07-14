from random import Random

from secret_blue.domain import JoinResult, Player, StartResult
from secret_blue.game_store import CreateResult, GameStore


def test_store_moves_a_valid_lobby_into_a_match():
    store = GameStore(Random(7))

    assert store.create_lobby(chat_id=-1, initiator_id=1) is CreateResult.CREATED
    for user_id in range(1, 6):
        assert store.join(-1, Player(user_id, str(user_id))) is JoinResult.JOINED

    assert store.start(-1, actor_id=1, is_admin=False) is StartResult.STARTED
    assert store.lobby(-1) is None
    assert store.match(-1) is not None
