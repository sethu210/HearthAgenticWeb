"""Free slots (HUB-LOGIC-004): filter a partner's candidate slots against the family diary."""

from __future__ import annotations

from datetime import date
from typing import Any

from hearth.logic.dates import is_iso_date, is_time, label, minutes, parse_date, weekday
from hearth.logic.feed import busy_intervals

MAX_CANDIDATES = 30


class UnknownMember(ValueError):
    pass


def free_slots(state: dict, candidates: list[dict], member_id: str,
               today: date | None = None) -> dict[str, list]:
    """Keep a slot when it lies inside an adult availability window that weekday (touching
    the edges is fine), at least one adult has no event or club then (for a child), and it
    doesn't overlap the member's events, clubs or school hours.
    Returns {fits: [slot + dateLabel], removed: [{slot, reasons}]}."""
    if not any(m["id"] == member_id for m in state.get("members", [])):
        raise UnknownMember(member_id)
    fits: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    for slot in candidates[:MAX_CANDIDATES]:
        reasons = _reasons(state, slot, member_id, today)
        if reasons:
            removed.append({"slot": slot, "reasons": reasons})
        else:
            fits.append({**slot, "dateLabel": label(slot["date"])})
    return {"fits": fits, "removed": removed}


def _reasons(state: dict, slot: dict, member_id: str, today: date | None) -> list[str]:
    if not (isinstance(slot, dict) and is_iso_date(slot.get("date")) and is_time(slot.get("start"))
            and is_time(slot.get("end")) and slot["start"] < slot["end"]):
        return ["bad_format"]
    day = parse_date(slot["date"])
    start, end = minutes(slot["start"]), minutes(slot["end"])
    reasons = []
    if today is not None and day < today:
        reasons.append("in_past")
    windows = [w for w in state.get("availability", []) if w["weekday"] == weekday(day)]
    if not any(minutes(w["from"]) <= start and end <= minutes(w["to"]) for w in windows):
        reasons.append("outside_availability")
    for b_start, b_end, why in busy_intervals(state, member_id, day):
        if start < b_end and b_start < end:
            reasons.append(why)
    member = next(m for m in state.get("members", []) if m["id"] == member_id)
    adults = [m["id"] for m in state.get("members", []) if m["role"] == "adult"]
    if member["role"] == "child" and adults and all(        # T-809: someone has to take them
            any(start < b_end and b_start < end for b_start, b_end, _ in busy_intervals(state, a, day))
            for a in adults):
        reasons.append("no_adult_free")
    return reasons
