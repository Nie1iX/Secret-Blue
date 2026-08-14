"""Background timeout handling for pending Secret Blue actions."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from html import escape

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from secret_blue.game import ElectionResult, Match, Phase
from secret_blue.game_store import GameStore
from secret_blue.i18n import Translator
from secret_blue.settings_store import SettingsStore


def expire_match(match: Match) -> str:
    """Apply a deterministic, non-destructive fallback for the current phase."""
    if match.phase is Phase.NOMINATE_CHANCELLOR:
        assert match.president_id is not None
        match.nominate_chancellor(match.president_id, match._eligible_chancellors()[0])
        return "nomination"
    if match.phase is Phase.VOTE:
        assert match.votes is not None
        for user_id in match.alive_player_ids:
            if user_id not in match.votes:
                result = match.vote(user_id, False)
                if result is not ElectionResult.PENDING:
                    break
        return "vote"
    if match.phase is Phase.PRESIDENT_DISCARD:
        assert match.president_id is not None and match.drawn_policies
        match.discard_policy(match.president_id, match.drawn_policies[0])
        return "president_discard"
    if match.phase is Phase.CHANCELLOR_ENACT:
        assert match.chancellor_id is not None and match.drawn_policies
        match.enact_policy(match.chancellor_id, match.drawn_policies[0])
        return "chancellor_enact"
    if match.phase is Phase.VETO:
        assert match.president_id is not None
        match.resolve_veto(match.president_id, accept=False)
        return "veto"
    return "executive_reminder"


async def clear_prompt_keyboards(bot: Bot, match: Match) -> None:
    """Remove controls and countdowns from every prompt of the completed phase."""
    for recipient_id, message_id in list(match.prompt_message_ids.items()):
        original = match.prompt_texts.get(recipient_id)
        try:
            if original:
                await bot.edit_message_text(
                    chat_id=recipient_id,
                    message_id=message_id,
                    text=original.rsplit("\n\n⏳", 1)[0],
                    reply_markup=None,
                )
            else:
                await bot.edit_message_reply_markup(
                    chat_id=recipient_id, message_id=message_id, reply_markup=None
                )
        except (TelegramBadRequest, TelegramForbiddenError):
            continue


async def watch_turn_timeouts(
    bot: Bot,
    games: GameStore,
    settings: SettingsStore,
    advance: Callable[[Bot, SettingsStore, GameStore, Match], Awaitable[None]],
    finish: Callable[[Bot, SettingsStore, GameStore, Match], Awaitable[None]],
) -> None:
    """Remind pending actors and resolve overdue safe phases."""
    countdown_bucket: int | None = None
    while True:
        now = datetime.now(UTC)
        bucket = int(now.timestamp()) // 10
        for match in games.matches():
            started = match.turn_started_at
            if started is None or match.phase is Phase.FINISHED:
                continue
            timeout = timedelta(minutes=settings.chat_timeout_minutes(match.chat_id))
            remaining = timeout - (now - started)
            translator = Translator(settings.chat_language(match.chat_id) or "en")
            if bucket != countdown_bucket:
                await _refresh_countdowns(bot, match, remaining)
            if remaining <= timedelta(minutes=1) and not match.timeout_reminder_sent:
                mentions = ", ".join(
                    f'<a href="tg://user?id={user_id}">{escape(match.players[user_id].name)}</a>'
                    for user_id in _pending_players(match)
                )
                if mentions:
                    await bot.send_message(
                        match.chat_id,
                        translator.text("timer.reminder", players=mentions),
                        parse_mode="HTML",
                    )
                match.timeout_reminder_sent = True
                games.save(match.chat_id)
            if remaining.total_seconds() > 0:
                continue
            outcome = expire_match(match)
            await bot.send_message(match.chat_id, translator.text(f"timeout.{outcome}"))
            if outcome != "executive_reminder":
                await clear_prompt_keyboards(bot, match)
                games.record_action(match.chat_id, now=now)
            games.save(match.chat_id)
            if outcome == "executive_reminder":
                match.turn_started_at = now
                match.timeout_reminder_sent = False
                games.save(match.chat_id)
            elif match.winner_party is not None:
                await finish(bot, settings, games, match)
            else:
                await advance(bot, settings, games, match)
        countdown_bucket = bucket
        await asyncio.sleep(1)


def _pending_players(match: Match) -> list[int]:
    if match.phase is Phase.NOMINATE_CHANCELLOR:
        return [] if match.president_id is None else [match.president_id]
    if match.phase is Phase.VOTE:
        assert match.votes is not None
        return [user_id for user_id in match.alive_player_ids if user_id not in match.votes]
    if match.phase is Phase.PRESIDENT_DISCARD:
        return [] if match.president_id is None else [match.president_id]
    if match.phase is Phase.CHANCELLOR_ENACT:
        return [] if match.chancellor_id is None else [match.chancellor_id]
    return [] if match.president_id is None else [match.president_id]


async def _refresh_countdowns(bot: Bot, match: Match, remaining: timedelta) -> None:
    seconds = max(0, int(remaining.total_seconds()))
    minutes, seconds = divmod(seconds, 60)
    for recipient_id, message_id in match.prompt_message_ids.items():
        original = match.prompt_texts.get(recipient_id)
        if not original:
            continue
        base = original.rsplit("\n\n⏳", 1)[0]
        try:
            await bot.edit_message_text(
                chat_id=recipient_id,
                message_id=message_id,
                text=f"{base}\n\n⏳ {minutes}:{seconds:02d}",
            )
        except (TelegramBadRequest, TelegramForbiddenError):
            continue
