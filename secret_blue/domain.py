"""Telegram-independent Secret Blue game state."""

from dataclasses import dataclass, field
from enum import Enum, auto


MIN_PLAYERS = 5
MAX_PLAYERS = 10


class JoinResult(Enum):
    """Possible outcomes of joining a lobby."""

    JOINED = auto()
    ALREADY_JOINED = auto()
    FULL = auto()
    STARTED = auto()
    MISSING = auto()


class StartResult(Enum):
    """Possible outcomes of starting a lobby."""

    STARTED = auto()
    UNAUTHORIZED = auto()
    TOO_FEW_PLAYERS = auto()
    MISSING = auto()


@dataclass(frozen=True)
class Player:
    """One Telegram player."""

    user_id: int
    name: str


@dataclass
class Lobby:
    """A group waiting for enough players to start."""

    chat_id: int
    initiator_id: int
    players: dict[int, Player] = field(default_factory=dict)
    started: bool = False

    @property
    def can_start(self) -> bool:
        """Whether the lobby contains a valid number of players."""
        return MIN_PLAYERS <= len(self.players) <= MAX_PLAYERS

    def join(self, player: Player) -> JoinResult:
        """Add a player if the lobby still accepts them."""
        if self.started:
            return JoinResult.STARTED
        if player.user_id in self.players:
            return JoinResult.ALREADY_JOINED
        if len(self.players) == MAX_PLAYERS:
            return JoinResult.FULL
        self.players[player.user_id] = player
        return JoinResult.JOINED

    def start(self, actor_id: int, is_admin: bool) -> StartResult:
        """Start the lobby when an authorized actor has enough players."""
        if actor_id != self.initiator_id and not is_admin:
            return StartResult.UNAUTHORIZED
        if not self.can_start:
            return StartResult.TOO_FEW_PLAYERS
        self.started = True
        return StartResult.STARTED
