"""Persistent user and group settings."""

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from secret_blue.i18n import SUPPORTED_LANGUAGES


@dataclass(frozen=True)
class DevelopmentActions:
    """Actions performed automatically for one development game."""

    user_id: int
    actions: str


@dataclass(frozen=True)
class SettingsStore:
    """Store language preferences in SQLite."""

    database_path: Path

    def __post_init__(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS user_settings "
                "(user_id INTEGER PRIMARY KEY, language TEXT NOT NULL)"
            )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS chat_settings "
                "(chat_id INTEGER PRIMARY KEY, language TEXT NOT NULL, "
                "timeout_minutes INTEGER NOT NULL DEFAULT 5)"
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(chat_settings)")}
            if "timeout_minutes" not in columns:
                connection.execute(
                    "ALTER TABLE chat_settings ADD COLUMN "
                    "timeout_minutes INTEGER NOT NULL DEFAULT 5"
                )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS bot_admins (user_id INTEGER PRIMARY KEY)"
            )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS development_games "
                "(chat_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, actions TEXT NOT NULL)"
            )

    def add_bot_admin(self, user_id: int) -> None:
        """Grant access to hidden development commands."""
        with sqlite3.connect(self.database_path) as connection:
            connection.execute("INSERT OR IGNORE INTO bot_admins(user_id) VALUES (?)", (user_id,))

    def is_bot_admin(self, user_id: int) -> bool:
        """Return whether a user may invoke development commands."""
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT 1 FROM bot_admins WHERE user_id = ?", (user_id,)
            ).fetchone()
        return row is not None

    def start_development_game(self, chat_id: int, user_id: int) -> None:
        """Start a fresh action log for one test game."""
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "INSERT INTO development_games(chat_id, user_id, actions) VALUES (?, ?, '') "
                "ON CONFLICT(chat_id) DO UPDATE SET user_id = excluded.user_id, actions = ''",
                (chat_id, user_id),
            )

    def append_development_action(self, chat_id: int, action: str) -> None:
        """Append one virtual-player action to a test-game log."""
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "UPDATE development_games SET actions = CASE WHEN actions = '' THEN ? "
                "ELSE actions || '\n' || ? END WHERE chat_id = ?",
                (action, action, chat_id),
            )

    def take_development_actions(self, chat_id: int) -> DevelopmentActions | None:
        """Return and clear accumulated development actions."""
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT user_id, actions FROM development_games WHERE chat_id = ?", (chat_id,)
            ).fetchone()
            if row is None or not row[1]:
                return None
            result = DevelopmentActions(int(row[0]), str(row[1]))
            connection.execute(
                "UPDATE development_games SET actions = '' WHERE chat_id = ?", (chat_id,)
            )
        return result

    def set_user_language(self, user_id: int, language: str) -> None:
        """Set one user's preferred language."""
        self._validate_language(language)
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "INSERT INTO user_settings(user_id, language) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET language = excluded.language",
                (user_id, language),
            )

    def set_chat_language(self, chat_id: int, language: str) -> None:
        """Set one group's display language."""
        self._validate_language(language)
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "INSERT INTO chat_settings(chat_id, language) VALUES (?, ?) "
                "ON CONFLICT(chat_id) DO UPDATE SET language = excluded.language",
                (chat_id, language),
            )

    def user_language(self, user_id: int) -> str | None:
        """Return a user's language, if selected."""
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT language FROM user_settings WHERE user_id = ?", (user_id,)
            ).fetchone()
        return None if row is None else str(row[0])

    def chat_language(self, chat_id: int) -> str | None:
        """Return a group's language, if selected."""
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT language FROM chat_settings WHERE chat_id = ?", (chat_id,)
            ).fetchone()
        return None if row is None else str(row[0])

    def chat_timeout_minutes(self, chat_id: int) -> int:
        """Return the configured turn timeout for a group."""
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT timeout_minutes FROM chat_settings WHERE chat_id = ?", (chat_id,)
            ).fetchone()
        return 5 if row is None else int(row[0])

    def set_chat_timeout_minutes(self, chat_id: int, minutes: int) -> None:
        """Set a bounded group turn timeout."""
        if minutes not in range(3, 8):
            raise ValueError("Turn timeout must be between 3 and 7 minutes")
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                "INSERT INTO chat_settings(chat_id, language, timeout_minutes) VALUES (?, ?, ?) "
                "ON CONFLICT(chat_id) DO UPDATE SET timeout_minutes = excluded.timeout_minutes",
                (chat_id, "en", minutes),
            )

    @staticmethod
    def _validate_language(language: str) -> None:
        if language not in SUPPORTED_LANGUAGES:
            raise ValueError(f"Unsupported language: {language}")
