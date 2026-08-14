"""Persistent completed-game history and aggregate statistics."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from secret_blue.game import Match, Phase


@dataclass(frozen=True)
class PlayerStatistics:
    """One player's completed-game totals in one group."""

    games: int
    wins: int
    survived: int


@dataclass(frozen=True)
class ChatStatistics:
    """Completed-game totals for one group."""

    games: int
    liberal_wins: int
    fascist_wins: int


@dataclass(frozen=True)
class StatisticsStore:
    """Record completed matches exactly once in SQLite."""

    database_path: Path

    def __post_init__(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS completed_matches ("
                "match_id TEXT PRIMARY KEY, chat_id INTEGER NOT NULL, winner_party TEXT NOT NULL, "
                "completed_at TEXT NOT NULL)"
            )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS completed_match_players ("
                "match_id TEXT NOT NULL, user_id INTEGER NOT NULL, role TEXT NOT NULL, "
                "party TEXT NOT NULL, alive INTEGER NOT NULL, PRIMARY KEY(match_id, user_id))"
            )

    def record(self, match: Match) -> bool:
        """Record a finished match once and return whether it was new."""
        if match.phase is not Phase.FINISHED or match.winner_party is None:
            raise ValueError("Only finished matches can be recorded")
        with sqlite3.connect(self.database_path) as connection:
            result = connection.execute(
                "INSERT OR IGNORE INTO completed_matches(match_id, chat_id, winner_party, "
                "completed_at) VALUES (?, ?, ?, ?)",
                (
                    match.match_id,
                    match.chat_id,
                    match.winner_party.value,
                    datetime.now(UTC).isoformat(),
                ),
            )
            if result.rowcount == 0:
                return False
            connection.executemany(
                "INSERT INTO completed_match_players(match_id, user_id, role, "
                "party, alive) VALUES (?, ?, ?, ?, ?)",
                [
                    (
                        match.match_id,
                        player.user_id,
                        player.role.value,
                        player.party.value,
                        int(player.alive),
                    )
                    for player in match.players.values()
                ],
            )
        return True

    def player_statistics(self, chat_id: int, user_id: int) -> PlayerStatistics:
        """Return one player's completed-game totals in one group."""
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT COUNT(*), "
                "COALESCE(SUM(player.party = match.winner_party), 0), "
                "COALESCE(SUM(player.alive), 0) "
                "FROM completed_match_players AS player "
                "JOIN completed_matches AS match ON match.match_id = player.match_id "
                "WHERE match.chat_id = ? AND player.user_id = ?",
                (chat_id, user_id),
            ).fetchone()
        assert row is not None
        return PlayerStatistics(games=int(row[0]), wins=int(row[1]), survived=int(row[2]))

    def player_statistics_all(self, user_id: int) -> PlayerStatistics:
        """Return one player's completed-game totals across all groups."""
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(player.party = match.winner_party), 0), "
                "COALESCE(SUM(player.alive), 0) FROM completed_match_players AS player "
                "JOIN completed_matches AS match ON match.match_id = player.match_id "
                "WHERE player.user_id = ?",
                (user_id,),
            ).fetchone()
        assert row is not None
        return PlayerStatistics(games=int(row[0]), wins=int(row[1]), survived=int(row[2]))

    def chat_statistics(self, chat_id: int) -> ChatStatistics:
        """Return completed-game totals for one group."""
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT COUNT(*), "
                "COALESCE(SUM(winner_party = 'liberal'), 0), "
                "COALESCE(SUM(winner_party = 'fascist'), 0) "
                "FROM completed_matches WHERE chat_id = ?",
                (chat_id,),
            ).fetchone()
        assert row is not None
        return ChatStatistics(games=int(row[0]), liberal_wins=int(row[1]), fascist_wins=int(row[2]))
