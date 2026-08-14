import subprocess
import sys

from secret_blue.settings_store import SettingsStore


def test_add_admin_script_records_telegram_user_id(tmp_path):
    database_path = tmp_path / "bot.db"

    result = subprocess.run(
        [
            sys.executable,
            "scripts/add_admin.py",
            "123456789",
            "--database",
            str(database_path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == "Added bot administrator: 123456789\n"
    assert SettingsStore(database_path).is_bot_admin(123456789)
