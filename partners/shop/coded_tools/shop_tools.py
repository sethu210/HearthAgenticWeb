"""Generic shop coded tools (SHP-ACT-001/002/003/008/009, ARC-PARTNER-002).

scripts/build.py writes a per-site shim (build/servers/<server>/coded_tools/<network>/shop_tools.py)
that subclasses these with `site_id` set. Callers are other sites' agents, so the tools take
nothing from sly_data. No tool places an order (ARC-HITL): hold_basket only holds.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from neuro_san.interfaces.coded_tool import CodedTool

from partners.shop import engine
from partners.shop.site import load_shop_site
from partners.shop.store import ShopStore

log = logging.getLogger("partners.tools")


def _given(args: dict, allowed: set[str]) -> dict:
    """Only the schema's arguments; null counts as not given (neuro-san sends null for omitted args)."""
    return {k: v for k, v in args.items() if k in allowed and v is not None}


class ShopTool(CodedTool):
    site_id = ""

    def run(self, site: dict, store: ShopStore, args: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def invoke_sync(self, args: dict[str, Any] | None, sly_data: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            site = load_shop_site(self.site_id)
            return self.run(site, ShopStore.for_site(self.site_id), args if isinstance(args, dict) else {})
        except Exception:                                   # noqa: BLE001 (PLT-ACT-002)
            log.exception("coded tool %s for %s failed", type(self).__name__, self.site_id)
            return {"ok": False, "reason": "internal_error"}

    async def async_invoke(self, args: dict[str, Any], sly_data: dict[str, Any]) -> Any:
        result = await asyncio.to_thread(self.invoke_sync, args, sly_data)
        return json.dumps(result, ensure_ascii=False)


class GetShopInfo(ShopTool):
    """SHP-ACT-001 (read)."""

    def run(self, site, store, args):
        return engine.get_info(site)


class SearchProducts(ShopTool):
    """SHP-ACT-002 (read). Same function as REST /api/search."""

    def run(self, site, store, args):
        args = _given(args, {"terms", "tags", "freeFrom", "max"})
        if not args.get("terms"):
            return engine.refusal("bad_terms", "terms", max=engine.MAX_TERMS)
        return engine.search(site, store, args)


class GetDeliverySlots(ShopTool):
    """SHP-ACT-003 (read)."""

    def run(self, site, store, args):
        return engine.delivery_slots(site, store, _given(args, {"fromDate"}))


class PriceBasket(ShopTool):
    """SHP-ACT-008 (read; a priced basket gets a basketId for hold_basket)."""

    def run(self, site, store, args):
        return engine.price_lines(site, store, _given(args, {"lines", "giftWrap"}), quote=True)


class HoldBasket(ShopTool):
    """SHP-ACT-009 (write, expires in 10 minutes; no personal data)."""

    def run(self, site, store, args):
        return engine.hold_basket(site, store, _given(args, {"basketId", "lines", "slotId", "giftWrap",
                                                             "expectedTotalP"}))
