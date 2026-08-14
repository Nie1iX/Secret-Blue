from datetime import UTC, datetime, timedelta
from random import Random

from secret_blue.domain import CANCELLATION_TIMEOUT, Player
from secret_blue.game_persistence import GamePersistence
from secret_blue.game_store import GameStore


NOW = datetime(2026, 8, 14, 12, tzinfo=UTC)


def test_any_member_can_cancel_lobby_after_fifteen_minutes():
    store = GameStore(Random(7))
    store.create_lobby(-1, 1)
    store.join(-1, Player(2, "2"))
    lobby = store.lobby(-1)
    assert lobby is not None
    lobby.created_at = NOW - CANCELLATION_TIMEOUT

    assert store.can_cancel(-1, 2, False, now=NOW)


def test_recent_game_is_only_cancelled_by_creator_or_admin():
    store = GameStore(Random(7))
    store.create_lobby(-1, 1)
    lobby = store.lobby(-1)
    assert lobby is not None
    lobby.created_at = NOW - CANCELLATION_TIMEOUT + timedelta(seconds=1)

    assert not store.can_cancel(-1, 2, False, now=NOW)
    assert store.can_cancel(-1, 1, False, now=NOW)
    assert store.can_cancel(-1, 2, True, now=NOW)


def test_match_activity_restarts_cancellation_timeout_and_persists(tmp_path):
    database = tmp_path / "bot.db"
    store = GameStore(Random(7), GamePersistence(database))
    store.create_lobby(-1, 1)
    for user_id in range(1, 6):
        store.join(-1, Player(user_id, str(user_id)))
    store.start(-1, 1, False)

    store.record_action(-1, now=NOW)
    store.save(-1)

    restored = GameStore(Random(99), GamePersistence(database)).match(-1)
    assert restored is not None
    assert restored.last_action_at == NOW
    assert not store.can_cancel(-1, 2, False, now=NOW + timedelta(minutes=14))
    assert store.can_cancel(-1, 2, False, now=NOW + CANCELLATION_TIMEOUT)
