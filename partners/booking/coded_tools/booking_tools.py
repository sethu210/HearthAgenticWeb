"""Generic booking coded tools (BKG-ACT-001/002/005, ARC-PARTNER-002).

scripts/build.py writes a per-site shim (build/servers/<server>/coded_tools/<network>/booking_tools.py)
that subclasses these with `site_id` set. Callers are other sites' agents, so the tools take
nothing from sly_data. No tool completes a booking (ARC-HITL): hold_slot only holds.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from neuro_san.interfaces.coded_tool import CodedTool

from partners.booking import engine
from partners.booking.site import load_site
from partners.booking.store import BookingStore

log = logging.getLogger("partners.tools")


class BookingTool(CodedTool):
    site_id = ""

    def run(self, site: dict, store: BookingStore, args: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def invoke_sync(self, args: dict[str, Any] | None, sly_data: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            site = load_site(self.site_id)
            return self.run(site, BookingStore.for_site(self.site_id), args if isinstance(args, dict) else {})
        except Exception:                                   # noqa: BLE001 (PLT-ACT-002)
            log.exception("coded tool %s for %s failed", type(self).__name__, self.site_id)
            return {"ok": False, "reason": "internal_error"}

    async def async_invoke(self, args: dict[str, Any], sly_data: dict[str, Any]) -> Any:
        result = await asyncio.to_thread(self.invoke_sync, args, sly_data)
        return json.dumps(result, ensure_ascii=False)


class GetBusinessInfo(BookingTool):
    """BKG-ACT-001 (read)."""

    def run(self, site, store, args):
        return engine.get_info(site)


class FindSlots(BookingTool):
    """BKG-ACT-002 (read). Same function as REST /api/slots."""

    def run(self, site, store, args):
        return engine.find_slots(site, store, args)


class HoldSlot(BookingTool):
    """BKG-ACT-005 (write, expires in 10 minutes; no personal data)."""

    def run(self, site, store, args):
        allowed = {"slotId", "serviceId", "category", "expectedPriceP", "age"}
        return engine.hold(site, store, {k: v for k, v in args.items() if k in allowed})
