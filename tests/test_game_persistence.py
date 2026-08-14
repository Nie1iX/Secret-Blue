from datetime import UTC, datetime
from random import Random

from secret_blue.domain import JoinResult, Player, StartResult
from secret_blue.game import Phase
from secret_blue.game_persistence import GamePersistence
from secret_blue.game_store import CreateResult, GameStore


def _started_store(database_path):
    persistence = GamePersistence(database_path)
    store = GameStore(Random(7), persistence)
    assert store.create_lobby(chat_id=-1, initiator_id=1) is CreateResult.CREATED
    for user_id in range(1, 6):
        assert store.join(-1, Player(user_id, str(user_id))) is JoinResult.JOINED
    assert store.start(-1, actor_id=1, is_admin=False) is StartResult.STARTED
    return store


def test_restores_a_pending_lobby_after_a_process_restart(tmp_path):
    database_path = tmp_path / "bot.db"
    store = GameStore(Random(7), GamePersistence(database_path))
    assert store.create_lobby(chat_id=-1, initiator_id=1) is CreateResult.CREATED
    assert store.join(-1, Player(1, "Ada")) is JoinResult.JOINED

    restored = GameStore(Random(99), GamePersistence(database_path)).lobby(-1)

    assert restored is not None
    assert restored.initiator_id == 1
    assert restored.players == {1: Player(1, "Ada")}


def test_restores_lobby_panel_message_id(tmp_path):
    database_path = tmp_path / "bot.db"
    store = GameStore(Random(7), GamePersistence(database_path))
    store.create_lobby(-1, 1)
    lobby = store.lobby(-1)
    assert lobby is not None
    lobby.message_id = 42
    store.save(-1)

    restored = GameStore(Random(99), GamePersistence(database_path)).lobby(-1)

    assert restored is not None
    assert restored.message_id == 42


def test_restores_active_match_after_a_process_restart(tmp_path):
    database_path = tmp_path / "bot.db"
    original_store = _started_store(database_path)
    original = original_store.match(-1)
    assert original is not None

    restored = GameStore(Random(99), GamePersistence(database_path)).match(-1)

    assert restored is not None
    assert restored.phase is Phase.NOMINATE_CHANCELLOR
    assert restored.match_id == original.match_id
    assert restored.turn_order == original.turn_order
    assert restored.policy_deck == original.policy_deck
    assert {user_id: player.role for user_id, player in restored.players.items()} == {
        user_id: player.role for user_id, player in original.players.items()
    }


def test_restores_a_snapshot_saved_after_a_match_transition(tmp_path):
    database_path = tmp_path / "bot.db"
    store = _started_store(database_path)
    match = store.match(-1)
    assert match is not None and match.president_id is not None
    candidate = next(user_id for user_id in match.alive_player_ids if user_id != match.president_id)
    match.nominate_chancellor(match.president_id, candidate)
    store.save(match.chat_id)

    restored = GameStore(Random(99), GamePersistence(database_path)).match(-1)

    assert restored is not None
    assert restored.phase is Phase.VOTE
    assert restored.nominated_chancellor_id == candidate
    assert restored.votes == {}


def test_restores_match_turn_timing_and_prompt_ids(tmp_path):
    database_path = tmp_path / "bot.db"
    store = _started_store(database_path)
    match = store.match(-1)
    assert match is not None
    match.begin_turn(datetime(2026, 8, 13, tzinfo=UTC))
    match.prompt_message_ids = {match.president_id: 99}  # type: ignore[dict-item]
    store.save(-1)

    restored = GameStore(Random(99), GamePersistence(database_path)).match(-1)

    assert restored is not None
    assert restored.turn_started_at == datetime(2026, 8, 13, tzinfo=UTC)
    assert restored.prompt_message_ids == {restored.president_id: 99}
