"""Daily reminders digest (ARC-REM-001, T-601).

`due_items` is the briefing (HUB-LOGIC-001) cut down to what needs doing: overdue and
"soon" items, so the windows are the briefing's (7 days for pet treatments, 30 for
renewals, vehicles and vaccines, and so on). `digest_lines` turns them into at most six
short lines, most urgent first. Deterministic and LLM-free: the reminders network only
triggers it.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from hearth.logic.briefing import briefing
from hearth.logic.dates import short_label

DIGEST_LINES = 6
LINE_MAX = 120
DUE = ("overdue", "soon")


def due_items(state: dict, today: date) -> list[dict[str, Any]]:
    return [item for item in briefing(state, today) if item["severity"] in DUE]


def _line(item: dict[str, Any], today: date) -> str:
    title = item["title"]
    lower = title.lower()
    when = short_label(item["dueIso"])
    if item["severity"] == "overdue":
        text = title if any(w in lower for w in ("overdue", "was due", "expired")) else f"Overdue: {title}"
    elif title.startswith(("Today", "Tomorrow")) or when in title or item["kind"] == "document":
        text = title                                  # the title already says when
    elif item["dueIso"] == today.isoformat():
        text = f"{title} today"
    else:
        text = f"{title} ({when})"
    return text if len(text) <= LINE_MAX else text[:LINE_MAX - 1] + "…"


def digest_lines(items: list[dict[str, Any]], today: date) -> list[str]:
    """At most DIGEST_LINES lines. When there are more items, the last line counts the rest."""
    if not items:
        return ["Nothing is overdue or due soon."]
    if len(items) <= DIGEST_LINES:
        return [_line(item, today) for item in items]
    shown = [_line(item, today) for item in items[:DIGEST_LINES - 1]]
    rest = len(items) - len(shown)
    return shown + [f"And {rest} more on the Today page."]
