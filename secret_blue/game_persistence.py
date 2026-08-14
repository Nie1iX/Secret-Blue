"""SQLite snapshots for active lobbies and matches."""

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from random import Random
from typing import Any
from uuid import uuid4

from secret_blue.domain import Lobby, Player
from secret_blue.game import Action, GamePlayer, Match, Phase, Policy, Role


@dataclass(frozen=True)
class GamePersistence:
    """Persist one active game state per Telegram chat."""

    database_path: Path

    def __post_init__(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS active_games "
                "(chat_id INTEGER PRIMARY KEY, kind TEXT NOT NULL, state TEXT NOT NULL)"
            )

    def load(self, random: Random) -> tuple[dict[int, Lobby], dict[int, Match]]:
        """Restore every active lobby and match from SQLite."""
        lobbies: dict[int, Lobby] = {}
        matches: dict[int, Match] = {}
        with sqlite3.connect(self.database_path) as connection:
            rows = connection.execute("SELECT chat_id, kind, state FROM active_games").fetchall()
        for chat_id, kind, encoded_state in rows:
            state = json.loads(str(encoded_state))
            if kind == "lobby":
                lobbies[int(chat_id)] = _lobby_from_state(state)
            elif kind == "match":
                matches[int(chat_id)] = _match_from_state(state, random)
            else:
                raise ValueError(f"Unknown active game kind: {kind}")
        return lobbies, matches

    def save_lobby(self, lobby: Lobby) -> None:
        """Store one pending lobby."""
        self._save(lobby.chat_id, "lobby", _lobby_to_state(lobby))

    def save_match(self, match: Match) -> None:
        """Store one active match."""
        self._save(match.chat_id, "match", _match_to_state(match))

    def delete(self, chat_id: int) -> None:
        """Remove an active lobby or match snapshot."""
        with sqlite3.connect(self.database_path) as connection:
            connection.execute("DELETE FROM active_games WHERE chat_id = ?", (chat_id,))

    def _save(self, chat_id: int, kind: str, state: dict[str, Any]) -> None:
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "INSERT INTO active_games(chat_id, kind, state) VALUES (?, ?, ?) "
                "ON CONFLICT(chat_id) DO UPDATE SET kind = excluded.kind, state = excluded.state",
                (chat_id, kind, json.dumps(state, separators=(",", ":"))),
            )


def _lobby_to_state(lobby: Lobby) -> dict[str, Any]:
    return {
        "chat_id": lobby.chat_id,
        "initiator_id": lobby.initiator_id,
        "players": [
            {
                "user_id": player.user_id,
                "name": player.name,
                "language_code": player.language_code,
            }
            for player in lobby.players.values()
        ],
        "started": lobby.started,
        "message_id": lobby.message_id,
        "created_at": lobby.created_at.isoformat(),
    }


def _lobby_from_state(state: dict[str, Any]) -> Lobby:
    players = {
        int(player["user_id"]): Player(
            user_id=int(player["user_id"]),
            name=str(player["name"]),
            language_code=(
                None if player.get("language_code") is None else str(player["language_code"])
            ),
        )
        for player in state["players"]
    }
    return Lobby(
        chat_id=int(state["chat_id"]),
        initiator_id=int(state["initiator_id"]),
        players=players,
        started=bool(state["started"]),
        message_id=_optional_int(state.get("message_id")),
        created_at=datetime.fromisoformat(str(state["created_at"]))
        if state.get("created_at")
        else datetime.now(UTC),
    )


def _match_to_state(match: Match) -> dict[str, Any]:
    return {
        "match_id": match.match_id,
        "chat_id": match.chat_id,
        "initiator_id": match.initiator_id,
        "players": [
            {
                "user_id": player.user_id,
                "name": player.name,
                "role": player.role.value,
                "language_code": player.language_code,
                "alive": player.alive,
            }
            for player in match.players.values()
        ],
        "turn_order": match.turn_order,
        "policy_deck": [policy.value for policy in match.policy_deck],
        "phase": match.phase.name,
        "president_index": match.president_index,
        "liberal_policies": match.liberal_policies,
        "fascist_policies": match.fascist_policies,
        "failed_elections": match.failed_elections,
        "president_id": match.president_id,
        "chancellor_id": match.chancellor_id,
        "nominated_chancellor_id": match.nominated_chancellor_id,
        "drawn_policies": _policy_values(match.drawn_policies),
        "votes": match.votes,
        "discard_pile": _policy_values(match.discard_pile),
        "previous_president_id": match.previous_president_id,
        "previous_chancellor_id": match.previous_chancellor_id,
        "pending_action": None if match.pending_action is None else match.pending_action.name,
        "winner_party": None if match.winner_party is None else match.winner_party.value,
        "round_number": match.round_number,
        "turn_started_at": None
        if match.turn_started_at is None
        else match.turn_started_at.isoformat(),
        "timeout_reminder_sent": match.timeout_reminder_sent,
        "prompt_message_ids": match.prompt_message_ids,
        "prompt_texts": match.prompt_texts,
        "last_action_at": match.last_action_at.isoformat(),
    }


def _match_from_state(state: dict[str, Any], random: Random) -> Match:
    players = {
        int(player["user_id"]): GamePlayer(
            user_id=int(player["user_id"]),
            name=str(player["name"]),
            role=Role(str(player["role"])),
            language_code=(
                None if player.get("language_code") is None else str(player["language_code"])
            ),
            alive=bool(player["alive"]),
        )
        for player in state["players"]
    }
    votes = state["votes"]
    return Match(
        chat_id=int(state["chat_id"]),
        initiator_id=int(state["initiator_id"]),
        players=players,
        turn_order=[int(user_id) for user_id in state["turn_order"]],
        policy_deck=[Policy(value) for value in state["policy_deck"]],
        phase=Phase[str(state["phase"])],
        random=random,
        match_id=str(state.get("match_id") or uuid4().hex),
        president_index=int(state["president_index"]),
        liberal_policies=int(state["liberal_policies"]),
        fascist_policies=int(state["fascist_policies"]),
        failed_elections=int(state["failed_elections"]),
        president_id=_optional_int(state["president_id"]),
        chancellor_id=_optional_int(state["chancellor_id"]),
        nominated_chancellor_id=_optional_int(state["nominated_chancellor_id"]),
        drawn_policies=_policies_from_state(state["drawn_policies"]),
        votes=None
        if votes is None
        else {int(user_id): bool(value) for user_id, value in votes.items()},
        discard_pile=_policies_from_state(state["discard_pile"]),
        previous_president_id=_optional_int(state["previous_president_id"]),
        previous_chancellor_id=_optional_int(state["previous_chancellor_id"]),
        pending_action=None
        if state["pending_action"] is None
        else Action[str(state["pending_action"])],
        winner_party=None if state["winner_party"] is None else Role(str(state["winner_party"])),
        round_number=int(state.get("round_number", 1)),
        turn_started_at=(
            None
            if state.get("turn_started_at") is None
            else datetime.fromisoformat(str(state["turn_started_at"]))
        ),
        timeout_reminder_sent=bool(state.get("timeout_reminder_sent", False)),
        prompt_message_ids={
            int(recipient): int(message_id)
            for recipient, message_id in state.get("prompt_message_ids", {}).items()
        },
        prompt_texts={
            int(recipient): str(text) for recipient, text in state.get("prompt_texts", {}).items()
        },
        last_action_at=datetime.fromisoformat(str(state["last_action_at"]))
        if state.get("last_action_at")
        else datetime.now(UTC),
    )


def _policy_values(policies: list[Policy] | None) -> list[str] | None:
    return None if policies is None else [policy.value for policy in policies]


def _policies_from_state(values: Any) -> list[Policy] | None:
    return None if values is None else [Policy(str(value)) for value in values]


def _optional_int(value: Any) -> int | None:
    return None if value is None else int(value)
