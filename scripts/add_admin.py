"""Add a Telegram user ID to the bot-administrator list."""

from argparse import ArgumentParser
from pathlib import Path
from sys import path


path.insert(0, str(Path(__file__).resolve().parents[1]))
from secret_blue.settings_store import SettingsStore


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("user_id", type=int, help="Telegram user ID")
    parser.add_argument(
        "--database", type=Path, default=Path("secret_blue.db"), help="SQLite database path"
    )
    arguments = parser.parse_args()
    SettingsStore(arguments.database).add_bot_admin(arguments.user_id)
    print(f"Added bot administrator: {arguments.user_id}")


if __name__ == "__main__":
    main()
