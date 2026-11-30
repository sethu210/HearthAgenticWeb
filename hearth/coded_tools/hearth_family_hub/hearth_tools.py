"""Coded tools for hearth_family_hub (HUB-ACT-001..007). Copied into build/ by scripts/build.py.

Each class is a thin wrapper over a hearth.ops function (PLT-ACT-001).
"""

from __future__ import annotations

from typing import Any

from hearth import ops, relay
from hearth.store import Store
from hearth.tools import HearthTool


class GetHouseholdOverview(HearthTool):
    """HUB-ACT-001 (read)."""

    def run(self, db: Store, household_id: str, args: dict[str, Any]) -> dict[str, Any]:
        return ops.get_overview(db, household_id)


class GetRecords(HearthTool):
    """HUB-ACT-002 (read)."""

    def run(self, db: Store, household_id: str, args: dict[str, Any]) -> dict[str, Any]:
        return ops.get_records(db, household_id, args.get("section"))


class FindFreeSlots(HearthTool):
    """HUB-ACT-003 (read)."""

    def run(self, db: Store, household_id: str, args: dict[str, Any]) -> dict[str, Any]:
        return ops.find_free_slots(db, household_id, args)


class AddTimelineItems(HearthTool):
    """HUB-ACT-004 (write, undoable)."""

    def run(self, db: Store, household_id: str, args: dict[str, Any]) -> dict[str, Any]:
        return ops.add_timeline_items(db, household_id, args.get("items"))


class UpdateRecord(HearthTool):
    """HUB-ACT-005 (write, undoable). Page-only ops are not reachable from here."""

    def run(self, db: Store, household_id: str, args: dict[str, Any]) -> dict[str, Any]:
        return ops.update_record(db, household_id, args, page=False)


class _PartnerCall(HearthTool):
    """HUB-ACT-007: the partner_call relay (ARC-PARTNER-001, hearth/relay.py)."""

    kind = ""

    def run_with_sly(self, db: Store, household_id: str, args: dict[str, Any],
                     sly_data: dict[str, Any]) -> dict[str, Any]:
        allowed = {"partner", "request", "recordId"} if self.kind == "booking" else {"partner", "request"}
        clean = {k: v for k, v in args.items() if k in allowed and v is not None}
        return relay.partner_call(db, household_id, sly_data, self.kind, clean)


class BookingPartnerCall(_PartnerCall):
    kind = "booking"


class ShopPartnerCall(_PartnerCall):
    kind = "shop"
