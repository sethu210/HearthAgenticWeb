"""The demo's school calendar, shared by Hearth's seed and Hullbridge Leisure (PTN-3).

Hearth's demo family has an INSET day about a week away and a half term 6-7 weeks away,
relative to the day the demo is loaded. Leisure's holiday club runs on exactly those days
(PTN-3: "on dates that match Hearth's seeded INSET and half-term days"), so both read the
dates from here. It is demo data only: a real club wouldn't know a family's school.
The dates are relative to today, so after a few days reload the demo (Settings) to keep
them in step.
"""

from __future__ import annotations

from datetime import date, timedelta

from common.dates import week_start


def next_school_day(day: date, at_least: int = 0) -> date:
    day = day + timedelta(days=at_least)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def inset_day(today: date) -> date:
    return next_school_day(today, 5)


def half_term(today: date) -> tuple[date, date]:
    """A Monday-to-Friday week 6-7 weeks out."""
    start = week_start(today + timedelta(days=42)) + timedelta(days=7)
    return start, start + timedelta(days=4)


def school_closures(today: date) -> set[str]:
    """ISO dates of the demo's INSET day and half-term weekdays."""
    start, _ = half_term(today)
    return {inset_day(today).isoformat(), *((start + timedelta(days=i)).isoformat() for i in range(5))}
