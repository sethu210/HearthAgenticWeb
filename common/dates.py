"""Dates, times and money helpers shared by Hearth and the partner engines (PLT-ACT-005, T-103).

All household dates are calendar dates in Europe/London. Day arithmetic uses `date`
objects, so it is unaffected by clock changes; only "today" and wall-clock conversions
need the time zone.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH = re.compile(r"^\d{4}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def today_london(now: datetime | None = None) -> date:
    """Today's date in London. `now` must be timezone-aware (defaults to the clock)."""
    now = now or datetime.now(timezone.utc)
    return now.astimezone(LONDON).date()


def to_london(moment: datetime) -> datetime:
    return moment.astimezone(LONDON)


def london_datetime(day: date, hhmm: str) -> datetime:
    """Wall-clock time in London as an aware datetime (handles GMT/BST)."""
    return datetime.combine(day, parse_time(hhmm), tzinfo=LONDON)


def is_iso_date(value: object) -> bool:
    if not isinstance(value, str) or not _ISO_DATE.match(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def is_month(value: object) -> bool:
    if not isinstance(value, str) or not _MONTH.match(value):
        return False
    return 1 <= int(value[5:]) <= 12


def is_time(value: object) -> bool:
    return isinstance(value, str) and bool(_TIME.match(value))


def parse_date(value: str) -> date:
    if not is_iso_date(value):
        raise ValueError(f"expected YYYY-MM-DD, got {value!r}")
    return date.fromisoformat(value)


def parse_time(value: str) -> time:
    if not is_time(value):
        raise ValueError(f"expected HH:MM, got {value!r}")
    return time(int(value[:2]), int(value[3:]))


def minutes(value: str) -> int:
    """'15:30' -> 930."""
    t = parse_time(value)
    return t.hour * 60 + t.minute


def hhmm(total_minutes: int) -> str:
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def label(day: date | str) -> str:
    """'Fri 4 Dec 2026'."""
    if isinstance(day, str):
        day = parse_date(day)
    return f"{WEEKDAYS[day.weekday()]} {day.day} {calendar.month_abbr[day.month]} {day.year}"


def short_label(day: date | str) -> str:
    """'Fri 4 Dec'."""
    if isinstance(day, str):
        day = parse_date(day)
    return f"{WEEKDAYS[day.weekday()]} {day.day} {calendar.month_abbr[day.month]}"


def weekday(day: date) -> str:
    return WEEKDAYS[day.weekday()]


def add_months(day: date, months: int) -> date:
    """Calendar months, clamped to the month end (31 Jan + 1 = 28/29 Feb)."""
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def month_end(value: str) -> date:
    """'2027-06' -> 2027-06-30."""
    if not is_month(value):
        raise ValueError(f"expected YYYY-MM, got {value!r}")
    year, month = int(value[:4]), int(value[5:])
    return date(year, month, calendar.monthrange(year, month)[1])


def week_start(day: date) -> date:
    """The Monday of day's week."""
    return day - timedelta(days=day.weekday())


def days_between(start: date, end: date) -> int:
    return (end - start).days


def date_range(start: date, days: int):
    for offset in range(days):
        yield start + timedelta(days=offset)


def age_on(birth_year: int, today: date) -> int:
    """Age from birth year only (HUB-DATA-002: no full dates of birth).

    Without a birthday we can't know if it has passed, so this is the age reached
    this calendar year minus one before July and as-is from July: close enough for
    "1 child aged 7" and never off by more than one.
    """
    return today.year - birth_year - (1 if today.month < 7 else 0)


def money_label(pence: int) -> str:
    """1250 -> '£12.50', -1299 -> '-£12.99'."""
    sign = "-" if pence < 0 else ""
    pounds, rest = divmod(abs(int(pence)), 100)
    return f"{sign}£{pounds:,}.{rest:02d}"


def dated(day: date | str) -> dict[str, str]:
    """{'iso': ..., 'label': ...} pair (PLT-ACT-005)."""
    if isinstance(day, str):
        day = parse_date(day)
    return {"iso": day.isoformat(), "label": label(day)}
