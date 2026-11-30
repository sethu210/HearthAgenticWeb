"""Kit for a day (HUB-LOGIC-002)."""

from __future__ import annotations

from typing import Any

from hearth.logic.dates import parse_date
from hearth.logic.feed import clubs_on, events_on


def kit_for_day(state: dict, date_iso: str) -> list[dict[str, Any]]:
    """Per child: events with kind "kit" plus the clubs that day ("Swimming bag")."""
    day = parse_date(date_iso)
    out = []
    for member in state.get("members", []):
        if member["role"] != "child":
            continue
        items = [e["title"] for e in events_on(state, day)
                 if e.get("kind") == "kit" and e.get("memberId") == member["id"]]
        items += [club.get("kit") or f"{club['title']} kit" for club in clubs_on(state, day)
                  if club["memberId"] == member["id"]]
        if items:
            out.append({"memberId": member["id"], "firstName": member["firstName"], "items": items})
    return out
