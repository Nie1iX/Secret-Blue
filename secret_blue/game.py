"""Rules engine for one Secret Blue match."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum, StrEnum, auto
from random import Random
from uuid import uuid4

from secret_blue.domain import Lobby


class Role(StrEnum):
    """Secret player roles."""

    LIBERAL = "liberal"
    FASCIST = "fascist"
    FASCIST_LEADER = "fascist_leader"


class Policy(StrEnum):
    """Policies in the draw pile."""

    LIBERAL = "liberal"
    FASCIST = "fascist"


class Phase(Enum):
    """The action currently expected from the match."""

    NOMINATE_CHANCELLOR = auto()
    VOTE = auto()
    PRESIDENT_DISCARD = auto()
    CHANCELLOR_ENACT = auto()
    VETO = auto()
    EXECUTIVE_ACTION = auto()
    FINISHED = auto()


class ElectionResult(Enum):
    """The state reached after recording a vote."""

    PENDING = auto()
    PASSED = auto()
    FAILED = auto()


class Action(Enum):
    """Executive actions unlocked by fascist policies."""

    PEEK = auto()
    INSPECT = auto()
    SPECIAL_ELECTION = auto()
    EXECUTE = auto()


@dataclass(frozen=True)
class ActionResult:
    """Information revealed by an executive action."""

    policies: tuple[Policy, ...] = ()
    party: Role | None = None
    target_id: int | None = None


_ROLE_SETS: dict[int, tuple[Role, ...]] = {
    5: (Role.LIBERAL, Role.LIBERAL, Role.LIBERAL, Role.FASCIST, Role.FASCIST_LEADER),
    6: (
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.FASCIST,
        Role.FASCIST_LEADER,
    ),
    7: (
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.FASCIST,
        Role.FASCIST,
        Role.FASCIST_LEADER,
    ),
    8: (
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.FASCIST,
        Role.FASCIST,
        Role.FASCIST_LEADER,
    ),
    9: (
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.FASCIST,
        Role.FASCIST,
        Role.FASCIST,
        Role.FASCIST_LEADER,
    ),
    10: (
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.LIBERAL,
        Role.FASCIST,
        Role.FASCIST,
        Role.FASCIST,
        Role.FASCIST_LEADER,
    ),
}

_FASCIST_ACTIONS: dict[int, tuple[Action | None, ...]] = {
    5: (None, None, Action.PEEK, Action.EXECUTE, Action.EXECUTE, None),
    6: (None, None, Action.PEEK, Action.EXECUTE, Action.EXECUTE, None),
    7: (None, Action.INSPECT, Action.SPECIAL_ELECTION, Action.EXECUTE, Action.EXECUTE, None),
    8: (None, Action.INSPECT, Action.SPECIAL_ELECTION, Action.EXECUTE, Action.EXECUTE, None),
    9: (
        Action.INSPECT,
        Action.INSPECT,
        Action.SPECIAL_ELECTION,
        Action.EXECUTE,
        Action.EXECUTE,
        None,
    ),
    10: (
        Action.INSPECT,
        Action.INSPECT,
        Action.SPECIAL_ELECTION,
        Action.EXECUTE,
        Action.EXECUTE,
        None,
    ),
}


@dataclass
class GamePlayer:
    """A player with secret match state."""

    user_id: int
    name: str
    role: Role
    language_code: str | None = None
    alive: bool = True

    @property
    def party(self) -> Role:
        """Return the visible party membership."""
        return Role.LIBERAL if self.role is Role.LIBERAL else Role.FASCIST


@dataclass
class Match:
    """Mutable state of a started match."""

    chat_id: int
    initiator_id: int
    players: dict[int, GamePlayer]
    turn_order: list[int]
    policy_deck: list[Policy]
    phase: Phase
    random: Random = field(repr=False)
    match_id: str = field(default_factory=lambda: uuid4().hex)
    president_index: int = 0
    liberal_policies: int = 0
    fascist_policies: int = 0
    failed_elections: int = 0
    president_id: int | None = None
    chancellor_id: int | None = None
    nominated_chancellor_id: int | None = None
    drawn_policies: list[Policy] | None = None
    votes: dict[int, bool] | None = None
    discard_pile: list[Policy] | None = None
    previous_president_id: int | None = None
    previous_chancellor_id: int | None = None
    pending_action: Action | None = None
    winner_party: Role | None = None
    round_number: int = 1
    turn_started_at: datetime | None = None
    timeout_reminder_sent: bool = False
    prompt_message_ids: dict[int, int] = field(default_factory=dict)
    prompt_texts: dict[int, str] = field(default_factory=dict)
    last_action_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @classmethod
    def from_lobby(cls, lobby: Lobby, random: Random) -> "Match":
        """Create a shuffled match from a valid lobby."""
        roles = list(_ROLE_SETS[len(lobby.players)])
        random.shuffle(roles)
        players = {
            user_id: GamePlayer(
                user_id=user_id,
                name=player.name,
                role=roles.pop(),
                language_code=player.language_code,
            )
            for user_id, player in lobby.players.items()
        }
        turn_order = list(players)
        random.shuffle(turn_order)
        policy_deck = [Policy.LIBERAL] * 6 + [Policy.FASCIST] * 11
        random.shuffle(policy_deck)
        match = cls(
            chat_id=lobby.chat_id,
            initiator_id=lobby.initiator_id,
            players=players,
            turn_order=turn_order,
            policy_deck=policy_deck,
            phase=Phase.NOMINATE_CHANCELLOR,
            random=random,
        )
        match.president_id = turn_order[0]
        match.discard_pile = []
        return match

    @property
    def alive_player_ids(self) -> list[int]:
        """Return player ids that can take part in the current round."""
        return [user_id for user_id in self.turn_order if self.players[user_id].alive]

    def nominate_chancellor(self, actor_id: int, candidate_id: int) -> None:
        """Nominate an eligible chancellor for the current president."""
        if self.phase is not Phase.NOMINATE_CHANCELLOR or actor_id != self.president_id:
            raise ValueError("Only the current president can nominate a chancellor")
        if candidate_id not in self._eligible_chancellors():
            raise ValueError("The selected chancellor is not eligible")
        self.nominated_chancellor_id = candidate_id
        self.votes = {}
        self.phase = Phase.VOTE

    def vote(self, actor_id: int, approve: bool) -> ElectionResult:
        """Record one living player's vote and resolve a complete election."""
        if self.phase is not Phase.VOTE or actor_id not in self.alive_player_ids:
            raise ValueError("This player cannot vote now")
        assert self.votes is not None
        if actor_id in self.votes:
            raise ValueError("This player has already voted")
        self.votes[actor_id] = approve
        if len(self.votes) < len(self.alive_player_ids):
            return ElectionResult.PENDING
        if sum(self.votes.values()) * 2 > len(self.alive_player_ids):
            self._pass_election()
            return ElectionResult.PASSED
        self._fail_election()
        return ElectionResult.FAILED

    def _eligible_chancellors(self) -> list[int]:
        candidates = [user_id for user_id in self.alive_player_ids if user_id != self.president_id]
        if len(candidates) > 4:
            candidates = [
                user_id
                for user_id in candidates
                if user_id not in {self.previous_president_id, self.previous_chancellor_id}
            ]
        elif self.previous_chancellor_id in candidates:
            candidates.remove(self.previous_chancellor_id)
        return candidates

    def _pass_election(self) -> None:
        assert self.president_id is not None
        assert self.nominated_chancellor_id is not None
        self.previous_president_id = self.president_id
        self.previous_chancellor_id = self.nominated_chancellor_id
        self.chancellor_id = self.nominated_chancellor_id
        self.nominated_chancellor_id = None
        self.failed_elections = 0
        if (
            self.fascist_policies >= 3
            and self.players[self.chancellor_id].role is Role.FASCIST_LEADER
        ):
            self.winner_party = Role.FASCIST
            self.phase = Phase.FINISHED
            return
        self._draw_policies(3)
        self.phase = Phase.PRESIDENT_DISCARD

    def _fail_election(self) -> None:
        self.nominated_chancellor_id = None
        self.failed_elections += 1
        if self.failed_elections == 3:
            self._anarchy()
            return
        self._advance_president()
        self.phase = Phase.NOMINATE_CHANCELLOR

    def _draw_policies(self, count: int) -> None:
        assert self.discard_pile is not None
        if len(self.policy_deck) < count:
            self.policy_deck.extend(self.discard_pile)
            self.discard_pile.clear()
            self.random.shuffle(self.policy_deck)
        self.drawn_policies = [self.policy_deck.pop() for _ in range(count)]

    def discard_policy(self, actor_id: int, policy: Policy) -> None:
        """Let the president discard one of three drawn policies."""
        if self.phase is not Phase.PRESIDENT_DISCARD or actor_id != self.president_id:
            raise ValueError("Only the current president can discard a policy")
        assert self.drawn_policies is not None
        if policy not in self.drawn_policies:
            raise ValueError("The selected policy was not drawn")
        self.drawn_policies.remove(policy)
        assert self.discard_pile is not None
        self.discard_pile.append(policy)
        self.phase = Phase.CHANCELLOR_ENACT

    def enact_policy(self, actor_id: int, policy: Policy) -> None:
        """Let the chancellor enact one of the two remaining policies."""
        if self.phase is not Phase.CHANCELLOR_ENACT or actor_id != self.chancellor_id:
            raise ValueError("Only the current chancellor can enact a policy")
        assert self.drawn_policies is not None
        if policy not in self.drawn_policies:
            raise ValueError("The selected policy was not drawn")
        self.drawn_policies.remove(policy)
        assert self.discard_pile is not None
        self.discard_pile.extend(self.drawn_policies)
        self.drawn_policies = None
        self._apply_policy(policy, trigger_action=True)

    def request_veto(self, actor_id: int) -> None:
        """Let the chancellor request a veto after five fascist policies."""
        if self.phase is not Phase.CHANCELLOR_ENACT or actor_id != self.chancellor_id:
            raise ValueError("Only the current chancellor can request a veto")
        if self.fascist_policies < 5:
            raise ValueError("The veto power is not available yet")
        self.phase = Phase.VETO

    def resolve_veto(self, actor_id: int, accept: bool) -> None:
        """Let the president accept or decline the chancellor's veto request."""
        if self.phase is not Phase.VETO or actor_id != self.president_id:
            raise ValueError("Only the current president can decide the veto")
        if not accept:
            self.phase = Phase.CHANCELLOR_ENACT
            return
        assert self.drawn_policies is not None
        assert self.discard_pile is not None
        self.discard_pile.extend(self.drawn_policies)
        self.drawn_policies = None
        self.failed_elections += 1
        if self.failed_elections == 3:
            self._anarchy()
            return
        self._next_round()

    def perform_action(self, actor_id: int, target_id: int | None = None) -> ActionResult:
        """Perform the executive action unlocked by the latest fascist policy."""
        if self.phase is not Phase.EXECUTIVE_ACTION or actor_id != self.president_id:
            raise ValueError("Only the current president can use this power")
        assert self.pending_action is not None
        action = self.pending_action
        self.pending_action = None
        if action is Action.PEEK:
            self._ensure_policy_count(3)
            self._next_round()
            return ActionResult(policies=tuple(self.policy_deck[-3:][::-1]))
        if (
            target_id is None
            or target_id not in self.alive_player_ids
            or target_id == self.president_id
        ):
            raise ValueError("The selected player is not eligible")
        if action is Action.INSPECT:
            party = self.players[target_id].party
            self._next_round()
            return ActionResult(party=party, target_id=target_id)
        if action is Action.SPECIAL_ELECTION:
            self.president_id = target_id
            self.phase = Phase.NOMINATE_CHANCELLOR
            return ActionResult(target_id=target_id)
        player = self.players[target_id]
        player.alive = False
        removed_index = self.turn_order.index(target_id)
        self.turn_order.remove(target_id)
        if removed_index <= self.president_index:
            self.president_index -= 1
        if player.role is Role.FASCIST_LEADER:
            self.winner_party = Role.LIBERAL
            self.phase = Phase.FINISHED
            return ActionResult(target_id=target_id)
        self._next_round()
        return ActionResult(target_id=target_id)

    def _apply_policy(self, policy: Policy, trigger_action: bool) -> None:
        if policy is Policy.LIBERAL:
            self.liberal_policies += 1
            if self.liberal_policies == 5:
                self.winner_party = Role.LIBERAL
                self.phase = Phase.FINISHED
                return
            self._next_round()
            return
        self.fascist_policies += 1
        if self.fascist_policies == 6:
            self.winner_party = Role.FASCIST
            self.phase = Phase.FINISHED
            return
        action = (
            _FASCIST_ACTIONS[len(self.players)][self.fascist_policies - 1]
            if trigger_action
            else None
        )
        if action is None:
            self._next_round()
            return
        self.pending_action = action
        self.phase = Phase.EXECUTIVE_ACTION

    def _anarchy(self) -> None:
        assert self.discard_pile is not None
        self.failed_elections = 0
        self.previous_president_id = None
        self.previous_chancellor_id = None
        self.chancellor_id = None
        self._ensure_policy_count(1)
        self._apply_policy(self.policy_deck.pop(), trigger_action=False)

    def _ensure_policy_count(self, count: int) -> None:
        assert self.discard_pile is not None
        if len(self.policy_deck) < count:
            self.policy_deck.extend(self.discard_pile)
            self.discard_pile.clear()
            self.random.shuffle(self.policy_deck)

    def _advance_president(self) -> None:
        self.president_index = (self.president_index + 1) % len(self.turn_order)
        self.president_id = self.turn_order[self.president_index]

    def begin_turn(self, now: datetime | None = None) -> None:
        """Start timing the current user-facing action."""
        self.turn_started_at = now or datetime.now(UTC)
        self.timeout_reminder_sent = False
        self.prompt_message_ids = {}
        self.prompt_texts = {}

    def _next_round(self) -> None:
        self._advance_president()
        self.round_number += 1
        self.phase = Phase.NOMINATE_CHANCELLOR
