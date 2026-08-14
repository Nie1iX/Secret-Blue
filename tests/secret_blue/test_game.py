from datetime import UTC, datetime
from random import Random

from secret_blue.domain import Lobby, Player
from secret_blue.game import _ROLE_COUNTS, Action, ElectionResult, Match, Phase, Role


def test_match_assigns_the_original_five_player_role_distribution():
    lobby = Lobby(chat_id=-1, initiator_id=1)
    for user_id in range(1, 6):
        lobby.join(Player(user_id, str(user_id)))

    match = Match.from_lobby(lobby, Random(7))

    assert sorted(player.role for player in match.players.values()) == [
        Role.FASCIST,
        Role.FASCIST_LEADER,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
    ]
    assert match.phase is Phase.NOMINATE_CHANCELLOR
    assert len(match.policy_deck) == 17


def test_role_counts_describe_five_player_role_distribution():
    assert _ROLE_COUNTS[5] == {
        Role.LIBERAL: 3,
        Role.FASCIST: 1,
        Role.FASCIST_LEADER: 1,
    }


def test_successful_election_draws_three_policies_for_the_president():
    lobby = Lobby(chat_id=-1, initiator_id=1)
    for user_id in range(1, 6):
        lobby.join(Player(user_id, str(user_id)))
    match = Match.from_lobby(lobby, Random(7))
    president_id = match.president_id
    assert president_id is not None
    chancellor_id = next(user_id for user_id in match.players if user_id != president_id)

    match.nominate_chancellor(president_id, chancellor_id)
    for user_id in match.players:
        result = match.vote(user_id, approve=True)

    assert result is ElectionResult.PASSED
    assert match.phase is Phase.PRESIDENT_DISCARD
    assert match.chancellor_id == chancellor_id
    assert match.drawn_policies is not None
    assert len(match.drawn_policies) == 3


def test_legislative_session_enacts_the_chancellors_selected_policy():
    lobby = Lobby(chat_id=-1, initiator_id=1)
    for user_id in range(1, 6):
        lobby.join(Player(user_id, str(user_id)))
    match = Match.from_lobby(lobby, Random(7))
    president_id = match.president_id
    assert president_id is not None
    chancellor_id = next(user_id for user_id in match.players if user_id != president_id)
    match.nominate_chancellor(president_id, chancellor_id)
    for user_id in match.players:
        match.vote(user_id, approve=True)
    assert match.drawn_policies is not None
    discarded = match.drawn_policies[0]

    match.discard_policy(president_id, discarded)
    assert match.phase is Phase.CHANCELLOR_ENACT
    assert match.drawn_policies is not None
    enacted = match.drawn_policies[0]
    match.enact_policy(chancellor_id, enacted)

    assert match.liberal_policies + match.fascist_policies == 1
    assert match.phase is Phase.NOMINATE_CHANCELLOR


def test_chancellor_can_request_and_president_can_accept_veto():
    match, president_id, chancellor_id = _elected_match()
    match.discard_policy(president_id, match.drawn_policies[0])  # type: ignore[index]
    match.fascist_policies = 5

    match.request_veto(chancellor_id)
    match.resolve_veto(president_id, accept=True)

    assert match.failed_elections == 1
    assert match.phase is Phase.NOMINATE_CHANCELLOR


def test_executing_fascist_leader_ends_the_match_for_liberals():
    match, president_id, _ = _elected_match()
    fascist_leader_id = next(
        user_id for user_id, player in match.players.items() if player.role is Role.FASCIST_LEADER
    )
    if fascist_leader_id == president_id:
        president_id = next(user_id for user_id in match.players if user_id != fascist_leader_id)
        match.president_id = president_id
    match.pending_action = Action.EXECUTE
    match.phase = Phase.EXECUTIVE_ACTION

    match.perform_action(president_id, fascist_leader_id)

    assert match.winner_party is Role.LIBERAL
    assert match.phase is Phase.FINISHED


def test_electing_fascist_leader_after_three_policies_ends_the_match_for_fascists():
    match, president_id, _ = _elected_match()
    fascist_leader_id = next(
        user_id for user_id, player in match.players.items() if player.role is Role.FASCIST_LEADER
    )
    match = Match.from_lobby(_lobby(), Random(7))
    match.fascist_policies = 3
    president_id = match.president_id
    assert president_id is not None and president_id != fascist_leader_id
    match.nominate_chancellor(president_id, fascist_leader_id)
    for user_id in match.players:
        match.vote(user_id, approve=True)

    assert match.winner_party is Role.FASCIST
    assert match.phase is Phase.FINISHED


def test_third_failed_election_enacts_the_top_policy():
    match = Match.from_lobby(_lobby(), Random(7))
    match.failed_elections = 2
    president_id = match.president_id
    assert president_id is not None
    chancellor_id = next(user_id for user_id in match.players if user_id != president_id)
    match.nominate_chancellor(president_id, chancellor_id)
    for user_id in match.players:
        result = match.vote(user_id, approve=False)

    assert result is ElectionResult.FAILED
    assert match.failed_elections == 0
    assert match.liberal_policies + match.fascist_policies == 1


def test_match_records_when_a_new_action_phase_starts():
    match = Match.from_lobby(_lobby(), Random(7))
    started = datetime(2026, 8, 13, tzinfo=UTC)

    match.begin_turn(started)

    assert match.turn_started_at == started
    assert match.timeout_reminder_sent is False
    assert match.prompt_message_ids == {}


def test_match_preserves_player_telegram_language_for_private_prompts():
    lobby = Lobby(-1, 1)
    for user_id in range(1, 6):
        lobby.join(Player(user_id, str(user_id), "ru" if user_id == 1 else "en"))

    match = Match.from_lobby(lobby, Random(7))

    assert match.players[1].language_code == "ru"


def _lobby() -> Lobby:
    lobby = Lobby(chat_id=-1, initiator_id=1)
    for user_id in range(1, 6):
        lobby.join(Player(user_id, str(user_id)))
    return lobby


def _elected_match() -> tuple[Match, int, int]:
    match = Match.from_lobby(_lobby(), Random(7))
    president_id = match.president_id
    assert president_id is not None
    chancellor_id = next(user_id for user_id in match.players if user_id != president_id)
    match.nominate_chancellor(president_id, chancellor_id)
    for user_id in match.players:
        match.vote(user_id, approve=True)
    return match, president_id, chancellor_id
