from random import Random

from secret_blue.development import (
    choose_development_action_target,
    fill_lobby,
    is_development_player,
    perform_development_actions,
)
from secret_blue.domain import Lobby, Player
from secret_blue.game import Action, Match, Phase


def test_devfill_adds_virtual_players_until_lobby_can_start():
    lobby = Lobby(chat_id=-100, initiator_id=1)
    lobby.join(Player(1, "Ada"))

    assert fill_lobby(lobby)
    assert lobby.can_start
    assert [player.name for player in lobby.players.values()] == [
        "Ada",
        "🤖 Dev 1",
        "🤖 Dev 2",
        "🤖 Dev 3",
        "🤖 Dev 4",
    ]
    assert all(is_development_player(user_id) for user_id in list(lobby.players)[1:])


def test_devfill_adds_requested_number_without_exceeding_lobby_limit():
    lobby = Lobby(chat_id=-100, initiator_id=1)
    lobby.join(Player(1, "Ada"))

    assert fill_lobby(lobby, 2)
    assert [player.name for player in lobby.players.values()] == [
        "Ada",
        "🤖 Dev 1",
        "🤖 Dev 2",
    ]

    assert fill_lobby(lobby, 20)
    assert len(lobby.players) == 10


def test_dev_executive_action_prefers_virtual_target_over_real_player():
    lobby = Lobby(-100, 1)
    lobby.join(Player(1, "Ada"))
    fill_lobby(lobby)
    match = Match.from_lobby(lobby, Random(7))
    dev_president = next(user_id for user_id in match.players if is_development_player(user_id))
    match.president_id = dev_president
    match.pending_action = Action.EXECUTE
    match.phase = Phase.EXECUTIVE_ACTION

    target = choose_development_action_target(match)

    assert is_development_player(target)
    assert target != dev_president


def test_virtual_president_nominates_without_telegram_input():
    lobby = Lobby(-100, 1)
    lobby.join(Player(1, "Ada"))
    fill_lobby(lobby)
    match = Match.from_lobby(lobby, Random(7))
    match.president_id = next(
        user_id for user_id in match.players if is_development_player(user_id)
    )

    actions = perform_development_actions(match)

    assert match.phase is Phase.VOTE
    assert match.nominated_chancellor_id is not None
    assert "nominated" in actions[0]


def test_virtual_players_vote_and_leave_real_vote_pending():
    lobby = Lobby(-100, 1)
    lobby.join(Player(1, "Ada"))
    fill_lobby(lobby)
    match = Match.from_lobby(lobby, Random(7))
    assert match.president_id is not None
    match.nominate_chancellor(match.president_id, match._eligible_chancellors()[0])

    actions = perform_development_actions(match)

    assert match.phase is Phase.VOTE
    assert match.votes is not None
    assert set(match.votes) == {
        user_id for user_id in match.players if is_development_player(user_id)
    }
    assert len(actions) == 4
