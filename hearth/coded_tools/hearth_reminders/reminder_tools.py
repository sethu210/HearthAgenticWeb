"""Coded tool for hearth_reminders (ARC-REM-001, T-601). Copied into build/ by scripts/build.py."""

from __future__ import annotations

from typing import Any

from hearth import ops
from hearth.store import HOUSEHOLD_ID, Store
from hearth.tools import HearthTool


class DueItems(HearthTool):
    """Read; with save=true it writes the daily digest (not a household change, no undo).

    The daily run comes from neuro-san's periodic event initiator, which (0.7.27) puts the
    manifest's sly_data inside user_message, where the server doesn't read it: the tool sees
    no sly_data (found live in T-602). Local Hearth has one household, so with no
    household_id this tool uses it. Only this read-and-digest tool falls back; every other
    Hearth tool still refuses with no_household.
    """

    def run(self, db: Store, household_id: str, args: dict[str, Any]) -> dict[str, Any]:
        return ops.due_items(db, household_id, {k: v for k, v in args.items() if k == "save" and v is not None})

    def invoke_sync(self, args: dict[str, Any] | None, sly_data: dict[str, Any] | None) -> dict[str, Any]:
        sly = dict(sly_data or {})
        sly.setdefault("household_id", HOUSEHOLD_ID)
        return super().invoke_sync(args, sly)
