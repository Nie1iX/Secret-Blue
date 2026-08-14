from secret_blue import app
from secret_blue.app import create_dispatcher
from secret_blue.config import Settings
from secret_blue.settings_store import SettingsStore


def test_application_dispatcher_includes_language_router(tmp_path):
    dispatcher = create_dispatcher(SettingsStore(tmp_path / "bot.db"))

    assert [router.name for router in dispatcher.sub_routers] == ["language", "game"]


def test_application_accepts_http_proxy(tmp_path):
    from aiogram.client.session.aiohttp import AiohttpSession

    settings = Settings("token", tmp_path / "bot.db", "http://127.0.0.1:10809")

    assert AiohttpSession(proxy=settings.proxy_url).proxy == settings.proxy_url


def test_private_command_menu_excludes_group_commands():
    assert [command.command for command in app.private_commands()] == [
        "start",
        "settings",
        "help",
        "rules",
        "symbols",
        "ping",
    ]


def test_group_command_menu_excludes_private_settings():
    commands = [command.command for command in app.group_commands()]

    assert "settings" not in commands
    assert "start_game" in commands


def test_private_command_menu_is_localized():
    assert app.private_commands("ru")[1].description == "Настройки"


def test_issue_router_and_private_command_are_enabled_only_with_destination(tmp_path):
    without_issue = app.create_dispatcher(SettingsStore(tmp_path / "without.db"))
    with_issue = app.create_dispatcher(
        SettingsStore(tmp_path / "with.db"), issues_chat_id=-100123456789
    )

    assert [router.name for router in without_issue.sub_routers] == ["language", "game"]
    assert [router.name for router in with_issue.sub_routers] == ["language", "issues", "game"]
    assert "issue" not in [command.command for command in app.private_commands()]
    assert "issue" in [
        command.command for command in app.private_commands(issue_enabled=True)
    ]
    assert "issue" not in app.GROUP_COMMAND_NAMES
