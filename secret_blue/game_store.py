"""In-memory ownership of lobbies and active matches."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum, auto
from random import Random

from secret_blue.domain import (
    CANCELLATION_TIMEOUT,
    JoinResult,
    LeaveResult,
    Lobby,
    Player,
    StartResult,
)
from secret_blue.game import Match
from secret_blue.game_persistence import GamePersistence


class CreateResult(Enum):
    """Possible outcomes of creating a lobby."""

    CREATED = auto()
    EXISTS = auto()


@dataclass
class GameStore:
    """Keep one game lifecycle per Telegram group."""

    random: Random
    persistence: GamePersistence | None = None
    _lobbies: dict[int, Lobby] = field(default_factory=dict)
    _matches: dict[int, Match] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.persistence is not None:
            self._lobbies, self._matches = self.persistence.load(self.random)

    def lobby(self, chat_id: int) -> Lobby | None:
        """Return the lobby for a group, if present."""
        return self._lobbies.get(chat_id)

    def match(self, chat_id: int) -> Match | None:
        """Return the active match for a group, if present."""
        return self._matches.get(chat_id)

    def create_lobby(self, chat_id: int, initiator_id: int) -> CreateResult:
        """Create a lobby when the group has no current game."""
        if chat_id in self._lobbies or chat_id in self._matches:
            return CreateResult.EXISTS
        self._lobbies[chat_id] = Lobby(chat_id=chat_id, initiator_id=initiator_id)
        self._save_lobby(chat_id)
        return CreateResult.CREATED

    def join(self, chat_id: int, player: Player) -> JoinResult:
        """Add one player to a pending lobby."""
        lobby = self.lobby(chat_id)
        if lobby is None:
            return JoinResult.MISSING
        active = self.active_game_for_player(player.user_id)
        if active is not None and active.chat_id != chat_id:
            return JoinResult.IN_OTHER_GAME
        result = lobby.join(player)
        if result is JoinResult.JOINED:
            self._save_lobby(chat_id)
        return result

    def leave(self, chat_id: int, user_id: int) -> LeaveResult:
        """Remove one user from a pending lobby."""
        lobby = self.lobby(chat_id)
        if lobby is None:
            return LeaveResult.STARTED if self.match(chat_id) is not None else LeaveResult.MISSING
        result = lobby.leave(user_id)
        if result is LeaveResult.LEFT:
            self._save_lobby(chat_id)
        return result

    def active_game_for_player(self, user_id: int) -> Lobby | Match | None:
        """Return the lobby or match containing a player."""
        for lobby in self._lobbies.values():
            if user_id in lobby.players:
                return lobby
        for match in self._matches.values():
            if user_id in match.players:
                return match
        return None

    def matches(self) -> list[Match]:
        """Return active matches for timeout processing."""
        return list(self._matches.values())

    def start(self, chat_id: int, actor_id: int, is_admin: bool) -> StartResult:
        """Start a valid authorized lobby."""
        lobby = self.lobby(chat_id)
        if lobby is None:
            return StartResult.MISSING
        result = lobby.start(actor_id=actor_id, is_admin=is_admin)
        if result is StartResult.STARTED:
            self._matches[chat_id] = Match.from_lobby(lobby, self.random)
            del self._lobbies[chat_id]
            self._save_match(chat_id)
        return result

    def cancel(self, chat_id: int) -> bool:
        """Remove a pending lobby or active match."""
        if chat_id in self._lobbies:
            del self._lobbies[chat_id]
            self._delete_snapshot(chat_id)
            return True
        if chat_id in self._matches:
            del self._matches[chat_id]
            self._delete_snapshot(chat_id)
            return True
        return False

    def can_cancel(
        self, chat_id: int, actor_id: int, is_admin: bool, *, now: datetime | None = None
    ) -> bool:
        """Allow owners/admins immediately and any participant after inactivity."""
        game = self.lobby(chat_id) or self.match(chat_id)
        if game is None:
            return False
        if actor_id == game.initiator_id or is_admin:
            return True
        if actor_id not in game.players:
            return False
        activity_at = game.created_at if isinstance(game, Lobby) else game.last_action_at
        return (now or datetime.now(UTC)) - activity_at >= CANCELLATION_TIMEOUT

    def record_action(self, chat_id: int, *, now: datetime | None = None) -> None:
        """Restart the abandonment timer after a successful game action."""
        match = self.match(chat_id)
        if match is not None:
            match.last_action_at = now or datetime.now(UTC)

    def save(self, chat_id: int) -> None:
        """Persist the current active state after a match transition."""
        if chat_id in self._lobbies:
            self._save_lobby(chat_id)
        elif chat_id in self._matches:
            self._save_match(chat_id)

    def _save_lobby(self, chat_id: int) -> None:
        if self.persistence is not None:
            self.persistence.save_lobby(self._lobbies[chat_id])

    def _save_match(self, chat_id: int) -> None:
        if self.persistence is not None:
            self.persistence.save_match(self._matches[chat_id])

    def _delete_snapshot(self, chat_id: int) -> None:
        if self.persistence is not None:
            self.persistence.delete(chat_id)
