import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "filename",
    [
        "family_calendar.py",
        "family_calendar_write.py",
        "hermes_setup_reference.py",
    ],
)
def test_python_syntax(filename):
    path = ROOT / "calendar" / filename
    ast.parse(path.read_text(encoding="utf-8"))


def test_calendar_write_commands_exist():
    source = (
        ROOT / "calendar" / "family_calendar_write.py"
    ).read_text(encoding="utf-8")

    for command in ["create", "move", "delete", "list"]:
        assert f'"{command}"' in source
