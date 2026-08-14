from secret_blue import handlers
from secret_blue.handlers import LanguageSelection, create_router, language_keyboard
from secret_blue.settings_store import SettingsStore


def test_language_keyboard_encodes_scope_and_language():
    keyboard = language_keyboard("user")
    callbacks = [button.callback_data for row in keyboard.inline_keyboard for button in row]

    assert LanguageSelection.unpack(callbacks[0]).scope == "user"
    assert {LanguageSelection.unpack(callback).language for callback in callbacks} == {"en", "ru"}


def test_language_router_can_be_constructed(tmp_path):
    router = create_router(SettingsStore(tmp_path / "bot.db"))

    assert router.name == "language"


def test_settings_is_a_private_language_command():
    assert handlers.PRIVATE_LANGUAGE_COMMANDS == ("settings", "language")


def test_language_labels_include_flags():
    assert handlers.LANGUAGE_LABELS == {"en": "🇬🇧 English", "ru": "🇷🇺 Русский"}


def test_language_keyboard_can_include_profile_back_button():
    keyboard = language_keyboard("user", back_label="← Back", back_callback_data="home:back")

    assert keyboard.inline_keyboard[-1][0].text == "← Back"
    assert keyboard.inline_keyboard[-1][0].callback_data == "home:back"
