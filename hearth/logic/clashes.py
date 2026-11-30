"""Clashes (HUB-LOGIC-003): overlaps per member, and pickups with every adult busy."""

from __future__ import annotations

from typing import Any

from hearth.logic.dates import date_range, hhmm, label, minutes, parse_date
from hearth.logic.feed import SCHOOL_END, busy_intervals, clubs_on, is_school_day

PICKUP_BEFORE = 15        # a pickup window starts 15 minutes before the end time
PICKUP_AFTER = 15


def _overlaps(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]          # touching ends don't clash


def pickup_windows(state: dict, member_id: str, day) -> list[tuple[int, int, str]]:
    windows = []
    if is_school_day(state, day):
        end = minutes(SCHOOL_END)
        windows.append((end - PICKUP_BEFORE, end + PICKUP_AFTER, "school pickup"))
    for club in clubs_on(state, day):
        if club["memberId"] == member_id:
            end = minutes(club["end"])
            windows.append((end - PICKUP_BEFORE, end + PICKUP_AFTER, f"{club['title']} pickup"))
    return windows


def clashes(state: dict, from_iso: str, to_iso: str) -> list[dict[str, Any]]:
    start, end = parse_date(from_iso), parse_date(to_iso)
    members = state.get("members", [])
    adults = [m for m in members if m["role"] == "adult"]
    found: list[dict[str, Any]] = []
    for day in date_range(start, (end - start).days + 1):
        for member in members:
            busy = busy_intervals(state, member["id"], day, include_school=False)
            for i, a in enumerate(busy):
                for b in busy[i + 1:]:
                    if _overlaps(a[:2], b[:2]):
                        found.append({"kind": "overlap", "dateIso": day.isoformat(),
                                      "dateLabel": label(day), "memberId": member["id"],
                                      "items": [a[2].split(":", 1)[-1], b[2].split(":", 1)[-1]],
                                      "start": hhmm(max(a[0], b[0])), "end": hhmm(min(a[1], b[1]))})
            if member["role"] != "child" or not adults:
                continue
            for window in pickup_windows(state, member["id"], day):
                busy_adults = [ad for ad in adults
                               if any(_overlaps(window[:2], b[:2])
                                      for b in busy_intervals(state, ad["id"], day, include_school=False))]
                if len(busy_adults) == len(adults):
                    found.append({"kind": "pickup", "dateIso": day.isoformat(), "dateLabel": label(day),
                                  "memberId": member["id"], "items": [window[2]],
                                  "start": hhmm(window[0]), "end": hhmm(window[1])})
    return found
