import pytest

from secret_blue.config import load_settings


def test_loads_required_bot_token_from_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bot.db"))

    settings = load_settings()

    assert settings.bot_token == "token"
    assert settings.database_path == tmp_path / "bot.db"


def test_rejects_missing_bot_token(monkeypatch):
    monkeypatch.delenv("BOT_TOKEN", raising=False)

    with pytest.raises(RuntimeError, match="BOT_TOKEN"):
        load_settings()


def test_loads_optional_proxy_url(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("PROXY_URL", "http://127.0.0.1:10809")

    settings = load_settings()

    assert settings.proxy_url == "http://127.0.0.1:10809"


def test_treats_empty_proxy_url_as_unset(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("PROXY_URL", "")

    assert load_settings().proxy_url is None


def test_loads_optional_issues_chat_id(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("ISSUES_CHAT_ID", "-100123456789")

    assert load_settings().issues_chat_id == -100123456789


def test_loads_without_issues_chat_id(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.delenv("ISSUES_CHAT_ID", raising=False)

    assert load_settings().issues_chat_id is None
