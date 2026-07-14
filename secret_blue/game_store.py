"""In-memory ownership of lobbies and active matches."""

from dataclasses import dataclass, field
from enum import Enum, auto
from random import Random

from secret_blue.domain import JoinResult, Lobby, Player, StartResult
from secret_blue.game import Match


class CreateResult(Enum):
    """Possible outcomes of creating a lobby."""

    CREATED = auto()
    EXISTS = auto()


@dataclass
class GameStore:
    """Keep one game lifecycle per Telegram group."""

    random: Random
    _lobbies: dict[int, Lobby] = field(default_factory=dict)
    _matches: dict[int, Match] = field(default_factory=dict)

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
        return CreateResult.CREATED

    def join(self, chat_id: int, player: Player) -> JoinResult:
        """Add one player to a pending lobby."""
        lobby = self.lobby(chat_id)
        if lobby is None:
            return JoinResult.MISSING
        return lobby.join(player)

    def start(self, chat_id: int, actor_id: int, is_admin: bool) -> StartResult:
        """Start a valid authorized lobby."""
        lobby = self.lobby(chat_id)
        if lobby is None:
            return StartResult.MISSING
        result = lobby.start(actor_id=actor_id, is_admin=is_admin)
        if result is StartResult.STARTED:
            self._matches[chat_id] = Match.from_lobby(lobby, self.random)
            del self._lobbies[chat_id]
        return result

    def cancel(self, chat_id: int) -> bool:
        """Remove a pending lobby or active match."""
        if chat_id in self._lobbies:
            del self._lobbies[chat_id]
            return True
        if chat_id in self._matches:
            del self._matches[chat_id]
            return True
        return False
