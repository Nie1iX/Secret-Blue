"""Development-only virtual players for testing a game through Telegram."""

from secret_blue.domain import MAX_PLAYERS, MIN_PLAYERS, Lobby, Player
from secret_blue.game import Action, ElectionResult, Match, Phase


_DEV_PLAYER_ID_BASE = -1_000_000_000_000_000


def is_development_player(user_id: int) -> bool:
    """Return whether an ID belongs to a local virtual player."""
    return user_id <= _DEV_PLAYER_ID_BASE


def fill_lobby(lobby: Lobby, player_count: int | None = None) -> bool:
    """Add virtual players until a lobby can start, or by an explicit count."""
    if player_count is None:
        player_count = MIN_PLAYERS - len(lobby.players)
    player_number = sum(is_development_player(user_id) for user_id in lobby.players) + 1
    added = False
    while player_count > 0 and len(lobby.players) < MAX_PLAYERS:
        lobby.join(
            Player(
                _DEV_PLAYER_ID_BASE - abs(lobby.chat_id) * 10 - player_number,
                f"🤖 Dev {player_number}",
            )
        )
        player_count -= 1
        player_number += 1
        added = True
    return added


def choose_development_action_target(match: Match) -> int:
    """Choose another virtual player when possible, protecting the real tester."""
    assert match.president_id is not None
    candidates = [user_id for user_id in match.alive_player_ids if user_id != match.president_id]
    return next(
        (user_id for user_id in candidates if is_development_player(user_id)), candidates[0]
    )


def perform_development_actions(match: Match) -> list[str]:
    """Perform every virtual-player decision currently available."""
    actions: list[str] = []
    if match.phase is Phase.NOMINATE_CHANCELLOR:
        if match.president_id is None or not is_development_player(match.president_id):
            return actions
        candidate = match._eligible_chancellors()[0]
        match.nominate_chancellor(match.president_id, candidate)
        actions.append(
            f"{match.players[match.president_id].name} nominated {match.players[candidate].name}."
        )
        return actions
    if match.phase is Phase.VOTE:
        assert match.votes is not None
        for user_id in match.alive_player_ids:
            if is_development_player(user_id) and user_id not in match.votes:
                result = match.vote(user_id, True)
                actions.append(f"{match.players[user_id].name} voted yes.")
                if result is not ElectionResult.PENDING:
                    break
        return actions
    if match.phase is Phase.PRESIDENT_DISCARD:
        if match.president_id is None or not is_development_player(match.president_id):
            return actions
        assert match.drawn_policies
        policy = match.drawn_policies[0]
        match.discard_policy(match.president_id, policy)
        actions.append(
            f"{match.players[match.president_id].name} discarded a {policy.value} policy."
        )
        return actions
    if match.phase is Phase.CHANCELLOR_ENACT:
        if match.chancellor_id is None or not is_development_player(match.chancellor_id):
            return actions
        assert match.drawn_policies
        policy = match.drawn_policies[0]
        match.enact_policy(match.chancellor_id, policy)
        actions.append(
            f"{match.players[match.chancellor_id].name} enacted a {policy.value} policy."
        )
        return actions
    if match.phase is Phase.VETO:
        if match.president_id is None or not is_development_player(match.president_id):
            return actions
        match.resolve_veto(match.president_id, accept=False)
        actions.append(f"{match.players[match.president_id].name} rejected the veto.")
        return actions
    if match.phase is Phase.EXECUTIVE_ACTION:
        if match.president_id is None or not is_development_player(match.president_id):
            return actions
        action = match.pending_action
        if action is None:
            return actions
        target = None if action is Action.PEEK else choose_development_action_target(match)
        match.perform_action(match.president_id, target)
        suffix = "" if target is None else f" on {match.players[target].name}"
        actions.append(
            f"{match.players[match.president_id].name} used {action.name.lower()}{suffix}."
        )
    return actions
