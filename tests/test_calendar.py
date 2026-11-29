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
CALENDAR_ID = "synthetic@group.calendar.google.com"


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
    reader.calendar_id = lambda: CALENDAR_ID
    monkeypatch.setenv("DOBBY_CALENDAR_ID", CALENDAR_ID)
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
    run, _, events = calendar_cli
    event = {"id": "event-1"}
    events.insert.return_value.execute.return_value = event
    events.patch.return_value.execute.return_value = event
    options = ["--title", "Test event"] if command == "create" else ["--id", event["id"]]

    run(
        "family_calendar_write.py", command, *options,
        "--start", "2026-02-12T10:00:00+00:00", "--end", "2026-02-12T11:00:00+00:00",
    )

    request = events.insert if command == "create" else events.patch
    kwargs = request.call_args.kwargs
    assert kwargs["calendarId"] == CALENDAR_ID
    assert kwargs["body"]["start"] == {
        "dateTime": "2026-02-12T11:00:00+01:00", "timeZone": "Europe/Zurich",
    }
    if command == "create":
        assert kwargs["body"]["summary"] == "Test event"
        events.get.assert_not_called()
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

    events.delete.assert_called_once_with(calendarId=CALENDAR_ID, eventId="event-1")
    events.delete.return_value.execute.assert_called_once()


@pytest.mark.parametrize("value", [None, "", "primary", "@group.calendar.google.com"])
def test_reader_rejects_unconfigured_or_invalid_calendar(calendar_cli, monkeypatch, value):
    run, _, _ = calendar_cli
    if value is None:
        monkeypatch.delenv("DOBBY_CALENDAR_ID", raising=False)
    else:
        monkeypatch.setenv("DOBBY_CALENDAR_ID", value)

    with pytest.raises(SystemExit, match="Configure DOBBY_CALENDAR_ID"):
        run("family_calendar.py", "check")


@pytest.mark.parametrize(
    ("args", "exception"),
    [
        (["list", "--days", "0"], SystemExit),
        (
            ["create", "--title", "Test event", "--start", "2026-02-12T10:00:00",
             "--end", "2026-02-12T11:00:00+00:00"],
            ValueError,
        ),
        (
            ["move", "--id", "event-1", "--start", "2026-02-12T11:00:00+00:00",
             "--end", "2026-02-12T10:00:00+00:00"],
            ValueError,
        ),
    ],
)
def test_invalid_command_does_not_open_google_client(calendar_cli, args, exception):
    run, reader, events = calendar_cli

    with pytest.raises(exception):
        run("family_calendar_write.py", *args)

    reader.calendar_events.assert_not_called()
    assert events.mock_calls == []


def test_delete_stops_if_event_lookup_fails(calendar_cli):
    run, _, events = calendar_cli
    events.get.return_value.execute.side_effect = RuntimeError("mock Calendar failure")

    with pytest.raises(RuntimeError, match="mock Calendar failure"):
        run("family_calendar_write.py", "delete", "--id", "event-1", "--yes")

    events.delete.assert_not_called()


def test_reader_rejects_extra_scopes_before_refresh(calendar_cli):
    run, _, _ = calendar_cli
    setup = sys.modules["setup"]
    setup._load_token_payload = Mock(
        return_value={"scopes": ["https://www.googleapis.com/auth/calendar", "unexpected-scope"]},
    )
    setup.check_auth = Mock()

    with pytest.raises(SystemExit, match="No valid Calendar-only token"):
        run("family_calendar.py", "check")

    setup.check_auth.assert_not_called()


def test_oauth_begin_requires_private_account_configuration(calendar_cli, monkeypatch):
    run, _, _ = calendar_cli
    monkeypatch.delenv("DOBBY_GOOGLE_ACCOUNT", raising=False)

    with pytest.raises(SystemExit, match="Configure DOBBY_GOOGLE_ACCOUNT"):
        run("family_calendar.py", "begin")


@pytest.mark.parametrize(
    "args",
    [
        ["list"],
        ["create", "--title", "Test event", "--start", "2026-02-12T10:00:00+00:00",
         "--end", "2026-02-12T11:00:00+00:00"],
        ["move", "--id", "event-1", "--start", "2026-02-12T10:00:00+00:00",
         "--end", "2026-02-12T11:00:00+00:00"],
        ["delete", "--id", "event-1", "--yes"],
    ],
)
def test_write_commands_fail_before_setup_without_calendar_id(calendar_cli, monkeypatch, args):
    run, reader, _ = calendar_cli
    reader.__dict__.update(runpy.run_path(str(ROOT / "calendar" / "family_calendar.py")))
    monkeypatch.delitem(sys.modules, "setup")
    monkeypatch.delenv("DOBBY_CALENDAR_ID")

    with pytest.raises(SystemExit, match="Configure DOBBY_CALENDAR_ID"):
        run("family_calendar_write.py", *args)


@pytest.mark.parametrize("args", [["week", "2026-03-23"], ["begin"], ["finish"]])
def test_read_and_oauth_commands_fail_before_setup_without_calendar_id(
    calendar_cli, monkeypatch, args,
):
    run, _, _ = calendar_cli
    monkeypatch.delitem(sys.modules, "setup")
    monkeypatch.delenv("DOBBY_CALENDAR_ID")

    with pytest.raises(SystemExit, match="Configure DOBBY_CALENDAR_ID"):
        run("family_calendar.py", *args)


def test_validate_config_requires_both_values_and_never_loads_setup(
    calendar_cli, monkeypatch, capsys,
):
    run, _, _ = calendar_cli
    monkeypatch.delitem(sys.modules, "setup")
    monkeypatch.delenv("DOBBY_GOOGLE_ACCOUNT", raising=False)

    with pytest.raises(SystemExit, match="Configure DOBBY_GOOGLE_ACCOUNT"):
        run("family_calendar.py", "validate-config")

    monkeypatch.setenv("DOBBY_GOOGLE_ACCOUNT", "example@example.invalid")
    run("family_calendar.py", "validate-config")

    assert capsys.readouterr().out == "Calendar configuration checks passed.\n"
    assert "setup" not in sys.modules


def test_check_reuses_installed_token_without_login_hint(calendar_cli, monkeypatch, capsys):
    run, _, events = calendar_cli
    monkeypatch.delenv("DOBBY_GOOGLE_ACCOUNT", raising=False)
    setup = sys.modules["setup"]
    setup.TOKEN_PATH = Path("synthetic-hermes/google_token.json")
    setup._load_token_payload = Mock(
        return_value={"scopes": ["https://www.googleapis.com/auth/calendar"]},
    )
    setup.check_auth = Mock(return_value=True)
    credentials = ModuleType("google.oauth2.credentials")
    credentials.Credentials = Mock()
    discovery = ModuleType("googleapiclient.discovery")
    discovery.build = Mock()
    discovery.build.return_value.events.return_value = events
    monkeypatch.setitem(sys.modules, credentials.__name__, credentials)
    monkeypatch.setitem(sys.modules, discovery.__name__, discovery)
    events.list.return_value.execute.return_value = {"accessRole": "writer"}

    run("family_calendar.py", "check")

    setup.check_auth.assert_called_once_with(quiet=True)
    credentials.Credentials.from_authorized_user_file.assert_called_once_with(
        str(setup.TOKEN_PATH),
    )
    assert events.list.call_args.kwargs["calendarId"] == CALENDAR_ID
    assert json.loads(capsys.readouterr().out) == {"accessRole": "writer"}
