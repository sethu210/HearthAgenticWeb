"""Pocket money tally (HUB-LOGIC-012)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from hearth.logic.dates import money_label, parse_date, week_start


def tally(state: dict, week_start_iso: str) -> list[dict[str, Any]]:
    """Per child: chores done Mon–Sun of the week and the pocket money earned."""
    start = week_start(parse_date(week_start_iso))
    end = (start + timedelta(days=6)).isoformat()
    first = start.isoformat()
    out = []
    for member in state.get("members", []):
        if member["role"] != "child":
            continue
        items, total = [], 0
        for chore in state.get("chores", []):
            if chore["memberId"] != member["id"]:
                continue
            done = sorted({d for d in chore.get("doneDates") or [] if first <= d <= end})
            earned = len(done) * (chore.get("valueP") or 0)
            total += earned
            items.append({"id": chore["id"], "title": chore["title"], "valueP": chore.get("valueP") or 0,
                          "doneDates": done, "done": len(done), "earnedP": earned,
                          "earnedLabel": money_label(earned)})
        out.append({"memberId": member["id"], "firstName": member["firstName"], "items": items,
                    "totalP": total, "totalLabel": money_label(total), "weekStartIso": first})
    return out
