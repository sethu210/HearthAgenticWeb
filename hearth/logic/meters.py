"""Meter reading trend (HUB-LOGIC-011)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from hearth.logic.dates import parse_date

RISE_FLAG = 0.25      # flag when usage per day rises by more than 25%


def trend(readings: list[dict]) -> dict[str, list[dict[str, Any]]]:
    """Per kind: usage per day between consecutive readings, and a flag for a > 25% rise
    against the previous period. A lower reading (meter replaced) starts a new series."""
    by_kind: dict[str, list[dict]] = defaultdict(list)
    for reading in readings:
        by_kind[reading["kind"]].append(reading)
    out: dict[str, list[dict[str, Any]]] = {}
    for kind, items in sorted(by_kind.items()):
        items.sort(key=lambda r: r["date"])
        periods: list[dict[str, Any]] = []
        previous_rate = None
        for a, b in zip(items, items[1:]):
            days = (parse_date(b["date"]) - parse_date(a["date"])).days
            usage = b["reading"] - a["reading"]
            if days <= 0 or usage < 0:
                previous_rate = None
                continue
            rate = usage / days
            period = {"fromIso": a["date"], "toIso": b["date"], "days": days, "usage": usage,
                      "perDay": round(rate, 2), "risePct": None, "flag": False}
            if previous_rate:
                rise = (rate - previous_rate) / previous_rate
                period["risePct"] = round(rise * 100, 1)
                period["flag"] = rise > RISE_FLAG
            periods.append(period)
            previous_rate = rate
        out[kind] = periods
    return out
