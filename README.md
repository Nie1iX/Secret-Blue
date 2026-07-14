# Secret Blue Telegram Bot

This project is derived from [d0tcc/Secret-Blue](https://github.com/d0tcc/Secret-Blue). It preserves the original game rules and the [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) license.

## Features

The bot runs on aiogram 3 with a Telegram-independent rules engine. It supports the full Secret Blue game lifecycle: lobbies, secret roles, elections, policy sessions, vetoes, executive powers, end-game conditions, and group voting reminders. Active games resume after a process restart, and completed games are retained for group statistics. Personal and group language choices are stored independently in SQLite; Russian and English are included.

## Localization

Localization uses aiogram's built-in gettext integration. Source catalogues are in `secret_blue/locales/<locale>/LC_MESSAGES/messages.po`; their compiled `messages.mo` files are included for runtime. After editing a catalogue, rebuild it before running the bot:

```bash
uv run pybabel compile --directory secret_blue/locales --domain messages
```

The middleware selects the saved group language for group events and the saved user language for private events. If no setting exists, it falls back to the supported base language from Telegram (for example, `ru-RU` becomes `ru`) and then English.

## Development

Install dependencies with [uv](https://docs.astral.sh/uv/):

```bash
uv sync --group dev
```

Set the bot token and optionally the SQLite database location:

```bash
export BOT_TOKEN=123456:token
export DATABASE_PATH=secret_blue.db
```

Run the new application:

```bash
uv run python -m secret_blue.app
```

Run the verification suite:

```bash
uv run --group dev pytest -q
uv run --group dev ruff check secret_blue tests
uv run --group dev mypy secret_blue
```

## Deployment

Copy the environment template, set a real token, and run the bot with Docker Compose:

```bash
cp .env.example .env
# edit .env and replace BOT_TOKEN
docker compose up --build -d
```

The Compose volume keeps the SQLite database at `/data/secret_blue.db` across container restarts. Stop the bot with `docker compose down`; add `--volumes` only when intentionally discarding its state.

## Language commands

- `/language` — choose the language for direct messages.
- `/grouplanguage` — choose the language for group messages. Only a group administrator can change it.

## Game commands

`/start`, `/help`, `/symbols`, `/rules`, `/ping`, `/newgame`, `/join`, `/startgame`, `/cancelgame`, `/board`, `/votes`, `/stats`, and `/calltovote`.
