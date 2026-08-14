"""Runtime configuration."""

from dataclasses import dataclass
from os import getenv
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    bot_token: str
    database_path: Path
    proxy_url: str | None
    issues_chat_id: int | None = None


def load_settings() -> Settings:
    """Load required settings from environment variables."""
    bot_token = getenv("BOT_TOKEN")
    if not bot_token:
        raise RuntimeError("BOT_TOKEN must be set")
    issues_chat_id = getenv("ISSUES_CHAT_ID")
    return Settings(
        bot_token=bot_token,
        database_path=Path(getenv("DATABASE_PATH", "secret_blue.db")),
        proxy_url=getenv("PROXY_URL") or None,
        issues_chat_id=int(issues_chat_id) if issues_chat_id else None,
    )
