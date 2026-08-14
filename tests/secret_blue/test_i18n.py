import asyncio
from types import SimpleNamespace

from aiogram.utils.i18n import I18n

from secret_blue.game import Role
from secret_blue.i18n import LocaleMiddleware, Translator
from secret_blue.settings_store import SettingsStore


def test_translates_message_with_arguments():
    assert Translator("ru").text("lobby.created") == "Новая игра создана!"
    assert Translator("en").text("lobby.joined", name="Ada") == "Ada joined the lobby."


def test_falls_back_to_english_for_unknown_language():
    translator = Translator("de")

    assert translator.language == "en"
    assert translator.text("lobby.created") == "New game created!"


def test_confirms_the_selected_language_in_the_selected_catalogue():
    assert Translator("ru").text("language.saved", language="English") == "Ваш язык: English."


def test_translates_role_and_policy_labels_from_the_gettext_catalogue():
    translator = Translator("ru")

    assert translator.text("label.fascist") == "Фашист"
    assert translator.text("label.policy.liberal") == "либеральный"


def test_localizes_the_fascist_leader_role_with_its_descriptive_saved_value():
    assert Role.FASCIST_LEADER.value == "fascist_leader"
    assert Translator("en").text("label.fascist_leader") == "Fascist Leader"
    assert Translator("ru").text("label.fascist_leader") == "Лидер фашистов"


def test_locale_middleware_uses_saved_group_language_before_user_language(tmp_path):
    store = SettingsStore(tmp_path / "bot.db")
    store.set_chat_language(-100, "ru")
    middleware = LocaleMiddleware(I18n(path=tmp_path), store)
    event = SimpleNamespace(
        chat=SimpleNamespace(id=-100, type="group"),
        from_user=SimpleNamespace(id=10, language_code="en-US"),
    )

    assert asyncio.run(middleware.get_locale(event, {})) == "ru"


def test_locale_middleware_normalizes_telegram_language_code(tmp_path):
    middleware = LocaleMiddleware(I18n(path=tmp_path), SettingsStore(tmp_path / "bot.db"))
    event = SimpleNamespace(
        chat=SimpleNamespace(id=10, type="private"),
        from_user=SimpleNamespace(id=10, language_code="ru-RU"),
    )

    assert asyncio.run(middleware.get_locale(event, {})) == "ru"
