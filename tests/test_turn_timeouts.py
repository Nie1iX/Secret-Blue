from random import Random

from secret_blue.domain import Lobby, Player
from secret_blue.game import Match, Phase
from secret_blue.game_timeouts import expire_match


def _match() -> Match:
    lobby = Lobby(-1, 1)
    for user_id in range(1, 6):
        lobby.join(Player(user_id, str(user_id)))
    return Match.from_lobby(lobby, Random(7))


def test_nomination_timeout_selects_first_eligible_candidate():
    match = _match()

    outcome = expire_match(match)

    assert outcome == "nomination"
    assert match.phase is Phase.VOTE
    assert match.nominated_chancellor_id is not None


def test_vote_timeout_counts_missing_votes_as_no():
    match = _match()
    assert match.president_id is not None
    candidate = match._eligible_chancellors()[0]
    match.nominate_chancellor(match.president_id, candidate)
    match.vote(match.alive_player_ids[0], True)

    outcome = expire_match(match)

    assert outcome == "vote"
    assert match.phase is Phase.NOMINATE_CHANCELLOR


def test_executive_action_timeout_never_selects_a_target():
    match = _match()
    match.phase = Phase.EXECUTIVE_ACTION
    original_alive = match.alive_player_ids.copy()

    outcome = expire_match(match)

    assert outcome == "executive_reminder"
    assert match.alive_player_ids == original_alive
    assert match.phase is Phase.EXECUTIVE_ACTION
