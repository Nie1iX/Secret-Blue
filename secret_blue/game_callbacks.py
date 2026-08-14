"""Typed callback payloads for game and private-home actions."""

from aiogram.filters.callback_data import CallbackData


class GameCallback(CallbackData, prefix="game"):
    chat_id: int
    operation: str
    value: str


class HomeCallback(CallbackData, prefix="home"):
    operation: str
