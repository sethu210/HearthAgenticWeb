"""iCalendar export (HUB-LOGIC-010): RFC 5545 VCALENDAR with VEVENT + VALARM.

Timed items use TZID=Europe/London with a VTIMEZONE block (Outlook requires one);
untimed items are all-day (VALUE=DATE). UIDs are stable: `<id>@hearth`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Iterable

from hearth.logic.dates import parse_date, parse_time

DEFAULT_ALARMS = (timedelta(days=7), timedelta(days=1))

VTIMEZONE = (
    "BEGIN:VTIMEZONE",
    "TZID:Europe/London",
    "BEGIN:DAYLIGHT",
    "TZOFFSETFROM:+0000",
    "TZOFFSETTO:+0100",
    "TZNAME:BST",
    "DTSTART:19700329T010000",
    "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU",
    "END:DAYLIGHT",
    "BEGIN:STANDARD",
    "TZOFFSETFROM:+0100",
    "TZOFFSETTO:+0000",
    "TZNAME:GMT",
    "DTSTART:19701025T020000",
    "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU",
    "END:STANDARD",
    "END:VTIMEZONE",
)


def escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def fold(line: str) -> str:
    """Fold to 75 octets per line (RFC 5545 §3.1), never splitting a UTF-8 character."""
    data = line.encode("utf-8")
    if len(data) <= 75:
        return line
    parts, current, limit = [], b"", 75
    for char in line:
        encoded = char.encode("utf-8")
        if len(current) + len(encoded) > limit:
            parts.append(current.decode("utf-8"))
            current, limit = b"", 74          # continuation lines start with a space
        current += encoded
    parts.append(current.decode("utf-8"))
    return "\r\n ".join(parts)


def _duration(delta: timedelta) -> str:
    days = delta.days
    seconds = delta.seconds
    if seconds == 0:
        return f"-P{days}D"
    return f"-P{days}DT{seconds // 3600}H{(seconds % 3600) // 60}M"


def _local(day: date, hhmm: str) -> str:
    t = parse_time(hhmm)
    return f"{day:%Y%m%d}T{t:%H%M}00"


def build(items: Iterable[dict], alarms: Iterable[timedelta] = DEFAULT_ALARMS,
          now: datetime | None = None) -> str:
    """items: {id, title, date: YYYY-MM-DD, start?: HH:MM, end?: HH:MM, description?}."""
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    alarms = tuple(alarms)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Hearth//Family organiser//EN",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH", *VTIMEZONE]
    for item in items:
        day = parse_date(item["date"])
        lines += ["BEGIN:VEVENT", f"UID:{item['id']}@hearth", f"DTSTAMP:{stamp}"]
        if item.get("start"):
            lines.append(f"DTSTART;TZID=Europe/London:{_local(day, item['start'])}")
            end = item.get("end") or _plus_hour(item["start"])
            end_day = day if end > item["start"] else day + timedelta(days=1)
            lines.append(f"DTEND;TZID=Europe/London:{_local(end_day, end)}")
        else:
            lines.append(f"DTSTART;VALUE=DATE:{day:%Y%m%d}")
            lines.append(f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}")
        lines.append(f"SUMMARY:{escape(item['title'])}")
        if item.get("description"):
            lines.append(f"DESCRIPTION:{escape(item['description'])}")
        for alarm in alarms:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{escape(item['title'])}",
                      f"TRIGGER:{_duration(alarm)}", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(line) for line in lines) + "\r\n"


def _plus_hour(hhmm: str) -> str:
    t = parse_time(hhmm)
    return f"{(t.hour + 1) % 24:02d}:{t.minute:02d}"
