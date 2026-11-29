"""Headless OAuth and read-only event listing for the configured family calendar."""
import argparse
import getpass
import json
import os
from datetime import date, datetime, time, timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

SCOPES = ["https://www.googleapis.com/auth/calendar"]


def calendar_id():
    value = os.environ.get("DOBBY_CALENDAR_ID", "").strip()
    if not value.endswith("@group.calendar.google.com") or value.startswith("@"):
        raise SystemExit("Configure DOBBY_CALENDAR_ID with the approved shared calendar ID.")
    return value


def google_account():
    value = os.environ.get("DOBBY_GOOGLE_ACCOUNT", "").strip()
    if not value:
        raise SystemExit("Configure DOBBY_GOOGLE_ACCOUNT with the approved Google account.")
    return value


def calendar_setup():
    import setup

    setup.SCOPES = SCOPES
    return setup


def flow(setup, **kwargs):
    from google_auth_oauthlib.flow import Flow
    return Flow.from_client_secrets_file(str(setup.CLIENT_SECRET_PATH), scopes=SCOPES, **kwargs)


def begin():
    calendar_id()
    account = google_account()
    setup = calendar_setup()
    f = flow(setup, redirect_uri=setup.REDIRECT_URI, autogenerate_code_verifier=True)
    url, state = f.authorization_url(access_type="offline", prompt="consent select_account", login_hint=account)
    setup._save_pending_auth(state=state, code_verifier=f.code_verifier)
    print(url)


def finish():
    calendar_id()
    setup = calendar_setup()
    pending = setup._load_pending_auth()
    callback = getpass.getpass("Paste the full OAuth redirect URL (hidden): ").strip()
    parsed = urlsplit(callback)
    params = parse_qs(parsed.query)
    if (parsed.scheme, parsed.netloc, parsed.path) not in {("http", "localhost:1", ""), ("http", "localhost:1", "/")} or params.get("state") != [pending["state"]] or len(params.get("code", [])) != 1:
        raise SystemExit("Invalid redirect or OAuth state; use the full URL from this session.")
    f = flow(setup, redirect_uri=pending["redirect_uri"], state=pending["state"], code_verifier=pending["code_verifier"])
    try:
        token = f.fetch_token(code=params["code"][0], timeout=20)
    except Exception as exc:
        raise SystemExit(f"OAuth exchange failed ({type(exc).__name__}); no token saved.") from None
    granted = token.get("scope", SCOPES)
    if isinstance(granted, str):
        granted = granted.split()
    if set(granted) != set(SCOPES) or not f.credentials.refresh_token:
        raise SystemExit("Unexpected scopes or missing refresh token; no token saved.")
    payload = setup._normalize_authorized_user_payload(json.loads(f.credentials.to_json()))
    payload["scopes"] = SCOPES
    setup.write_private_json(setup.TOKEN_PATH, payload)
    setup.PENDING_AUTH_PATH.unlink(missing_ok=True)
    print("Calendar token saved. Run check to verify calendar access.")


def calendar_events():
    calendar_id()
    setup = calendar_setup()
    if setup._load_token_payload().get("scopes") != SCOPES or not setup.check_auth(quiet=True):
        raise SystemExit("No valid Calendar-only token.")

    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = Credentials.from_authorized_user_file(str(setup.TOKEN_PATH))
    return build("calendar", "v3", credentials=creds).events()


def metadata(events):
    return events.list(calendarId=calendar_id(), maxResults=1, fields="summary,timeZone,accessRole").execute()


def list_week(events, meta, monday):
    tz = ZoneInfo(meta["timeZone"])
    start = datetime.combine(monday, time.min, tz)
    end = datetime.combine(monday + timedelta(days=7), time.min, tz)
    req = events.list(calendarId=calendar_id(), timeMin=start.isoformat(), timeMax=end.isoformat(), singleEvents=True, orderBy="startTime", fields="nextPageToken,items(summary,start,end,status)")
    items = []
    while req is not None:
        page = req.execute()
        items.extend(page.get("items", []))
        req = events.list_next(req, page)
    return dict(calendar=meta, start=start.isoformat(), end_exclusive=end.isoformat(), count=len(items), events=items)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("begin", "finish", "check", "validate-config"):
        sub.add_parser(name)
    sub.add_parser("week").add_argument("monday", type=date.fromisoformat)
    args = parser.parse_args()
    if args.action == "validate-config":
        calendar_id()
        google_account()
        print("Calendar configuration checks passed.")
    elif args.action == "begin":
        begin()
    elif args.action == "finish":
        finish()
    else:
        events = calendar_events()
        meta = metadata(events)
        result = meta if args.action == "check" else list_week(events, meta, args.monday)
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
