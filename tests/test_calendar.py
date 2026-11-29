import ast
import json
import runpy
import sys
from datetime import date
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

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


@pytest.fixture
def calendar_cli(monkeypatch):
    events = Mock()
    setup = ModuleType("setup")
    reader = ModuleType("family_calendar")
    reader.CALENDAR = "synthetic-calendar"
    reader.calendar_events = Mock(return_value=events)
    monkeypatch.setitem(sys.modules, "setup", setup)
    monkeypatch.setitem(sys.modules, "family_calendar", reader)

    def run(script, *args):
        monkeypatch.setattr(sys, "argv", [script, *args])
        return runpy.run_path(str(ROOT / "calendar" / script), run_name="__main__")

    return run, reader, events


def test_week_listing_follows_pagination(calendar_cli):
    _, _, events = calendar_cli
    reader = runpy.run_path(str(ROOT / "calendar" / "family_calendar.py"))
    first_page = Mock()
    first_page.execute.return_value = {"items": [{"summary": "First"}], "nextPageToken": "next"}
    second_page = Mock()
    second_page.execute.return_value = {"items": [{"summary": "Second"}]}
    events.list.return_value = first_page
    events.list_next.side_effect = [second_page, None]

    result = reader["list_week"](events, {"timeZone": "Europe/Zurich"}, date(2026, 3, 23))

    assert result["events"] == [{"summary": "First"}, {"summary": "Second"}]
    assert result["count"] == 2
    assert events.list.call_args.kwargs["timeMin"] == "2026-03-23T00:00:00+01:00"
    assert events.list.call_args.kwargs["timeMax"] == "2026-03-30T00:00:00+02:00"


@pytest.mark.parametrize("command", ["create", "move"])
def test_calendar_write_uses_configured_calendar(calendar_cli, capsys, command):
    run, reader, events = calendar_cli
    event = {"id": "event-1"}
    events.insert.return_value.execute.return_value = event
    events.get.return_value.execute.return_value = event
    events.patch.return_value.execute.return_value = event
    options = ["--title", "Test event"] if command == "create" else ["--id", event["id"]]

    run(
        "family_calendar_write.py", command, *options,
        "--start", "2026-02-12T10:00:00+00:00", "--end", "2026-02-12T11:00:00+00:00",
    )

    request = events.insert if command == "create" else events.patch
    kwargs = request.call_args.kwargs
    assert kwargs["calendarId"] == reader.CALENDAR
    assert kwargs["body"]["start"] == {
        "dateTime": "2026-02-12T11:00:00+01:00", "timeZone": "Europe/Zurich",
    }
    if command == "create":
        assert kwargs["body"]["summary"] == "Test event"
        events.get.assert_called_once_with(calendarId=reader.CALENDAR, eventId=event["id"])
    else:
        assert kwargs["eventId"] == event["id"]
    assert json.loads(capsys.readouterr().out) == event


def test_delete_requires_explicit_confirmation(calendar_cli):
    run, reader, events = calendar_cli

    with pytest.raises(SystemExit, match="2"):
        run("family_calendar_write.py", "delete", "--id", "event-1")

    reader.calendar_events.assert_not_called()
    events.delete.assert_not_called()

    events.get.return_value.execute.return_value = {"summary": "Test event"}
    run("family_calendar_write.py", "delete", "--id", "event-1", "--yes")

    events.delete.assert_called_once_with(calendarId=reader.CALENDAR, eventId="event-1")
    events.delete.return_value.execute.assert_called_once()
