"""Renewal radar (HUB-LOGIC-009)."""

from __future__ import annotations

from datetime import date
from typing import Any

from hearth.logic.dates import label, money_label, parse_date

RADAR_DAYS = 45
CHECKLIST = ("Get 2 quotes", "Check whether it auto-renews", "Ask for a loyalty price")


def radar(state: dict, today: date) -> list[dict[str, Any]]:
    """Renewals ending in 0..45 days, soonest first."""
    out = []
    for renewal in state.get("renewals", []):
        end = parse_date(renewal["endDate"])
        days_left = (end - today).days
        if not 0 <= days_left <= RADAR_DAYS:
            continue
        item: dict[str, Any] = {
            "id": renewal["id"], "kind": renewal["kind"], "provider": renewal.get("provider"),
            "endIso": end.isoformat(), "endLabel": label(end), "daysLeft": days_left,
            "checklist": list(CHECKLIST),
        }
        annual, last_year = renewal.get("annualP"), renewal.get("lastYearP")
        if annual is not None:
            item.update(annualP=annual, annualLabel=money_label(annual))
        if last_year is not None:
            item.update(lastYearP=last_year, lastYearLabel=money_label(last_year))
        if annual is not None and last_year:
            change = annual - last_year
            item.update(changeP=change, changeLabel=money_label(change),
                        changePct=round(change * 100 / last_year, 1))
        out.append(item)
    out.sort(key=lambda r: (r["daysLeft"], r["kind"]))
    return out
