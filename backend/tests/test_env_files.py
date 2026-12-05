"""Environment file loading used by manage.py."""

import os

from config.settings.env import load_env_files, parse_env_file


def test_parse_env_file_follows_shell_assignment_rules():
    text = """
# comment
DJANGO_SETTINGS_MODULE=config.settings.prod
export LOG_LEVEL=INFO
EMPTY=
COMMENTED=value   # trailing comment
HASH=abc#def
SINGLE='literal $HOME # kept'
DOUBLE="say \\"hi\\" \\\\ x # y"
DATABASE_URL=postgres://axolotl-status:0a1b2c@127.0.0.1:5432/axolotl-status
not a line
1BAD=x
"""
    assert parse_env_file(text) == {
        "DJANGO_SETTINGS_MODULE": "config.settings.prod",
        "LOG_LEVEL": "INFO",
        "EMPTY": "",
        "COMMENTED": "value",
        "HASH": "abc#def",
        "SINGLE": "literal $HOME # kept",
        "DOUBLE": 'say "hi" \\ x # y',
        "DATABASE_URL": "postgres://axolotl-status:0a1b2c@127.0.0.1:5432/axolotl-status",
    }


def test_existing_environment_and_earlier_files_win(tmp_path, monkeypatch):
    root = tmp_path / "root.env"
    local = tmp_path / "local.env"
    root.write_text("A=root\nB=root\n", encoding="utf-8")
    local.write_text("B=local\nC=local\n", encoding="utf-8")
    monkeypatch.setenv("A", "process")
    for key in ("B", "C"):
        monkeypatch.delenv(key, raising=False)

    loaded = load_env_files([root, tmp_path / "missing.env", local])

    assert loaded == [root, local]
    assert (os.environ["A"], os.environ["B"], os.environ["C"]) == ("process", "root", "local")
