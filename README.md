# Secret Blue Telegram Bot

This project is derived from [d0tcc/Secret-Blue](https://github.com/d0tcc/Secret-Blue). It preserves the original game rules and the [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) license.

## Features

The bot runs on aiogram 3 with a Telegram-independent rules engine. It supports the full Secret Blue game lifecycle: editable button-driven lobbies, secret roles, elections, policy sessions, vetoes, executive powers, end-game conditions, contextual board summaries, turn countdowns, and reminders. Active games resume after a process restart, and completed games are retained for statistics. Personal and group language choices and group turn timeouts are stored independently in SQLite; Russian and English are included.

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

Build and publish the production image to GitHub Container Registry:

```bash
make build
make push
```

The image is available as `ghcr.io/nie1ix/secret-blue` with the current commit
SHA and `latest` tags. `make build-and-push` runs both steps. These commands
require a clean Git worktree; use an explicit manual tag only when needed:

```bash
make FORCE=1 TAG=manual-2026-08-14 build-and-push
```

On the server, keep `.env`, `compose.production.yaml`, `Makefile`, and
`secret_blue.db` in one directory. After logging into GHCR once, deploy with:

```bash
make deploy
```

This pulls the `latest` image and recreates the bot. For rollback to a specific
published commit, run `make TAG=<commit-sha> deploy`. The production Compose
configuration stores SQLite in `./secret_blue.db` and connects the bot to the
external `telegram-xray` Docker network.

## Private-chat commands

- `/start` — welcome message.
- `/settings` — choose the language for direct messages.
- `/help`, `/rules`, `/symbols`, `/ping`
- `/issue <text>` — send feedback to the developer when `ISSUES_CHAT_ID` is configured.

## Group commands

`/start`, `/help`, `/symbols`, `/rules`, `/ping`, `/newgame`, `/join`, `/leave`, `/start_game`, `/cancelgame`, `/board`, `/votes`, `/stats`, `/calltovote`, and `/grouplanguage`.

`/startgame` remains available as a compatibility alias for `/start_game`.

## Bot administrators

The hidden `/devfill` command is available only to IDs stored in `bot_admins`.
Without an argument, it fills the current lobby with virtual players up to the
five-player minimum. Pass a number to add exactly that many virtual players,
for example `/devfill 6` (the lobby maximum is still 10 players).
Virtual players automatically nominate, vote, legislate, and use executive
powers; destructive powers prefer another virtual player so the real tester
can continue the match. The administrator receives private action reports.

Grant access in a local database with:

```bash
uv run python scripts/add_admin.py 123456789
```

For Docker Compose, add `--database /data/secret_blue.db`.
