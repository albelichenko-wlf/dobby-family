import argparse
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from family_calendar import calendar_events, calendar_id

TZ = ZoneInfo("Europe/Zurich")

def date_value(text):
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError("Date must include +01:00 or +02:00")
    return dt.astimezone(TZ)

def schedule(start, end):
    a, b = date_value(start), date_value(end)
    if b <= a:
        raise ValueError("End must be after start")
    return {
        "start": {"dateTime": a.isoformat(),
                  "timeZone": "Europe/Zurich"},
        "end": {"dateTime": b.isoformat(),
                "timeZone": "Europe/Zurich"}
    }

p = argparse.ArgumentParser()
sub = p.add_subparsers(dest="action", required=True)

ls = sub.add_parser("list")
ls.add_argument("--days", type=int, default=30)

create = sub.add_parser("create")
create.add_argument("--title", required=True)
create.add_argument("--start", required=True)
create.add_argument("--end", required=True)
create.add_argument("--location")
create.add_argument("--description")

move = sub.add_parser("move")
move.add_argument("--id", required=True)
move.add_argument("--start", required=True)
move.add_argument("--end", required=True)

delete = sub.add_parser("delete")
delete.add_argument("--id", required=True)
delete.add_argument("--yes", action="store_true", required=True)

args = p.parse_args()

if args.action == "list":
    if not 1 <= args.days <= 365:
        p.error("--days must be between 1 and 365")
    events = calendar_events()
    now = datetime.now(TZ)
    response = events.list(
        calendarId=calendar_id(),
        timeMin=now.isoformat(),
        timeMax=(now + timedelta(days=args.days)).isoformat(),
        singleEvents=True,
        orderBy="startTime",
        maxResults=250
    ).execute()
    result = [
        {k: e.get(k) for k in
         ("id", "summary", "start", "end", "status")}
        for e in response.get("items", [])
    ]

elif args.action == "create":
    body = {"summary": args.title, **schedule(args.start, args.end)}
    for field in ("location", "description"):
        value = getattr(args, field)
        if value is not None:
            body[field] = value
    result = calendar_events().insert(calendarId=calendar_id(), body=body).execute()

elif args.action == "move":
    body = schedule(args.start, args.end)
    result = calendar_events().patch(
        calendarId=calendar_id(),
        eventId=args.id,
        body=body
    ).execute()

elif args.action == "delete":
    events = calendar_events()
    event = events.get(
        calendarId=calendar_id(), eventId=args.id
    ).execute()
    events.delete(
        calendarId=calendar_id(), eventId=args.id
    ).execute()
    result = {
        "status": "deleted",
        "id": args.id,
        "summary": event.get("summary")
    }

print(json.dumps(result, ensure_ascii=False, indent=2))
