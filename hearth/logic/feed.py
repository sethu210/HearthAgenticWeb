"""What happens on a given day: events, clubs, bins, medicines, bookings, closures.

Shared by the briefing, kit, clashes, free slots and the 14-day agenda (HUB-UI-002).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from hearth.logic.dates import date_range, label, minutes, parse_date, weekday

SCHOOL_START = "08:45"           # HUB-LOGIC-004 default school hours
SCHOOL_END = "15:15"


def closure_on(state: dict, day: date) -> dict | None:
    """The schoolTerms entry (INSET, half term, holiday) covering day, if any."""
    iso = day.isoformat()
    for term in state.get("schoolTerms", []):
        if term["kind"] == "inset":
            if term.get("date") == iso:
                return term
        elif term.get("from") and term.get("to") and term["from"] <= iso <= term["to"]:
            return term
    return None


def is_school_day(state: dict, day: date) -> bool:
    return day.weekday() < 5 and closure_on(state, day) is None


def events_on(state: dict, day: date) -> list[dict]:
    """Events on day, including weekly repeats of earlier events."""
    iso = day.isoformat()
    found = []
    for event in state.get("events", []):
        if event["date"] == iso:
            found.append(event)
        elif event.get("recurring") == "weekly":
            first = parse_date(event["date"])
            if first < day and (day - first).days % 7 == 0:
                found.append(event)
    return found


def clubs_on(state: dict, day: date) -> list[dict]:
    """Weekly clubs; they don't run on closure days or school holidays."""
    if closure_on(state, day) is not None:
        return []
    name = weekday(day)
    return [club for club in state.get("clubs", []) if club["weekday"] == name]


def bins_on(state: dict, day: date) -> list[dict]:
    found = []
    for bin_ in state.get("bins", []):
        anchor = parse_date(bin_["anchor"])
        if weekday(day) != bin_["weekday"]:
            continue
        weeks = (day - anchor).days // 7
        if (day - anchor).days % 7 == 0 and weeks % bin_["everyWeeks"] == 0:
            found.append(bin_)
    return found


def medicines_on(state: dict, day: date) -> list[dict]:
    iso = day.isoformat()
    return [m for m in state.get("medicines", []) if m["from"] <= iso <= m["to"]]


def bookings_on(state: dict, day: date) -> list[dict]:
    iso = day.isoformat()
    return [b for b in state.get("bookings", []) if b.get("date") == iso]


def busy_intervals(state: dict, member_id: str, day: date,
                   include_school: bool = True) -> list[tuple[int, int, str]]:
    """(start, end, reason) in minutes for a member on a day. Untimed events don't block."""
    intervals: list[tuple[int, int, str]] = []
    for event in events_on(state, day):
        if event.get("memberId") == member_id and event.get("start"):
            start = minutes(event["start"])
            end = minutes(event["end"]) if event.get("end") else start + 60
            intervals.append((start, end, f"event:{event['title']}"))
    for club in clubs_on(state, day):
        if club["memberId"] == member_id:
            intervals.append((minutes(club["start"]), minutes(club["end"]), f"club:{club['title']}"))
    member = next((m for m in state.get("members", []) if m["id"] == member_id), None)
    if include_school and member and member["role"] == "child" and is_school_day(state, day):
        intervals.append((minutes(SCHOOL_START), minutes(SCHOOL_END), "school_hours"))
    return intervals


def agenda(state: dict, start: date, days: int = 14) -> list[dict[str, Any]]:
    """Per-day entries for the Calendar module."""
    out = []
    for day in date_range(start, days):
        entries: list[dict[str, Any]] = []
        closure = closure_on(state, day)
        if closure:
            entries.append({"kind": "closure", "title": _closure_title(closure)})
        for event in events_on(state, day):
            entries.append({"kind": "event", "id": event["id"], "title": event["title"],
                            "start": event.get("start"), "end": event.get("end"),
                            "memberId": event.get("memberId"), "eventKind": event.get("kind")})
        for club in clubs_on(state, day):
            entries.append({"kind": "club", "id": club["id"], "title": club["title"],
                            "start": club["start"], "end": club["end"], "memberId": club["memberId"]})
        for bin_ in bins_on(state, day):
            entries.append({"kind": "bin", "title": f"{bin_['kind'].replace('_', ' ').capitalize()} bin collection"})
        for medicine in medicines_on(state, day):
            for at in medicine.get("times") or []:
                entries.append({"kind": "medicine", "id": medicine["id"], "title": medicine["label"],
                                "start": at, "memberId": medicine.get("memberId")})
        for booking in bookings_on(state, day):
            entries.append({"kind": "booking", "id": booking["id"], "title": booking["summary"],
                            "ref": booking.get("ref")})
        for task in state.get("tasks", []):
            if task.get("due") == day.isoformat() and task["status"] == "open":
                entries.append({"kind": "task", "id": task["id"], "title": task["title"],
                                "memberId": task.get("memberId")})
        entries.sort(key=lambda e: (e.get("start") or "", e["kind"], e["title"]))
        out.append({"dateIso": day.isoformat(), "dateLabel": label(day), "entries": entries})
    return out


def _closure_title(term: dict) -> str:
    return {"inset": "INSET day (school closed)", "half_term": "Half term",
            "holiday": "School holiday"}[term["kind"]]

