import pytest

from secret_blue.settings_store import SettingsStore


def test_user_language_is_independent_of_group_language(tmp_path):
    store = SettingsStore(tmp_path / "bot.db")
    store.set_user_language(10, "ru")
    store.set_chat_language(-20, "en")

    assert store.user_language(10) == "ru"
    assert store.chat_language(-20) == "en"
    assert store.user_language(11) is None
    assert store.chat_language(-21) is None


def test_rejects_unsupported_language(tmp_path):
    store = SettingsStore(tmp_path / "bot.db")

    with pytest.raises(ValueError, match="Unsupported language"):
        store.set_user_language(10, "de")


def test_group_turn_timeout_has_default_and_can_be_changed(tmp_path):
    store = SettingsStore(tmp_path / "bot.db")

    assert store.chat_timeout_minutes(-1) == 5
    store.set_chat_timeout_minutes(-1, 7)
    assert store.chat_timeout_minutes(-1) == 7

    with pytest.raises(ValueError, match="timeout"):
        store.set_chat_timeout_minutes(-1, 2)


def test_bot_administrators_and_development_log_are_persistent(tmp_path):
    store = SettingsStore(tmp_path / "bot.db")
    store.add_bot_admin(42)
    store.start_development_game(-1, 42)
    store.append_development_action(-1, "🤖 Dev 1 voted yes")

    assert store.is_bot_admin(42)
    report = SettingsStore(tmp_path / "bot.db").take_development_actions(-1)
    assert report is not None
    assert report.user_id == 42
    assert report.actions == "🤖 Dev 1 voted yes"
    assert store.take_development_actions(-1) is None
