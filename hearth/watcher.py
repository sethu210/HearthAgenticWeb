"""Hold watcher (ARC-HITL-003, T-404), run by Hearth's gateway.

The relay records each hold a partner returns (Store.add_watch). Every few seconds the
watcher asks each held hold's partner for its status, server to server
(GET <partner>/api/holds/<id>, no personal data), until it is confirmed, declined or
expired, for at most WATCH_LIMIT. A confirmed hold is logged as a Hearth booking, with
Undo (ops.log_booking). If the partner can't be reached after the limit, the outcome is
"unknown" and nothing is logged.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from common.config import get_site, load_config, site_origin
from hearth import ops
from hearth.store import Store, now_iso

log = logging.getLogger("hearth.watcher")
POLL_S = 3.0
WATCH_LIMIT = timedelta(minutes=12)        # the 10-minute hold, plus slack for the confirm click
TERMINAL = {"confirmed", "declined", "expired"}


async def check_once(store: Store, http: httpx.AsyncClient, *, config: dict | None = None,
                     now: datetime | None = None) -> list[dict[str, Any]]:
    """One pass over held watches. Returns what changed: [{holdId, status, ref?, undoId?}]."""
    config = config or load_config()
    now = now or datetime.now(timezone.utc)
    changed = []
    for watch in store.watches(status="held", limit=200):
        site = get_site(config, watch["partner"])
        try:
            response = await http.get(f"{site_origin(config, site)}/api/holds/{watch['hold_id']}", timeout=5)
            status = response.json() if response.status_code in (200, 404) else None
        except (httpx.HTTPError, ValueError):
            status = None
        if status is not None and response.status_code == 404:
            status = {"status": "expired"}                   # the partner no longer knows it
        if status is None or status.get("status") not in TERMINAL:
            created = datetime.fromisoformat(watch["created_at"])
            if now - created > WATCH_LIMIT:
                store.update_watch(watch["hold_id"], status="unknown" if status is None else "expired",
                                   checked_at=now_iso())
                changed.append({"holdId": watch["hold_id"], "status": "unknown" if status is None else "expired"})
            continue
        update: dict[str, Any] = {"status": status["status"], "checked_at": now_iso()}
        if status["status"] == "confirmed":
            result = ops.log_booking(store, watch["household_id"], watch, status)
            update["ref"] = status.get("ref")
            if result.get("ok"):
                update["undo_id"] = result.get("undoId")
            else:
                log.warning("could not log booking for a confirmed hold: %s", result.get("reason"))
        store.update_watch(watch["hold_id"], **update)
        changed.append({"holdId": watch["hold_id"], **{k: v for k, v in update.items() if k != "checked_at"}})
    return changed


async def run_forever(store: Store, transport: httpx.AsyncBaseTransport | None = None,
                      poll_s: float = POLL_S) -> None:
    async with httpx.AsyncClient(transport=transport) as http:
        while True:
            try:
                await check_once(store, http)
            except Exception:                                  # noqa: BLE001 keep watching
                log.exception("hold watcher pass failed")
            await asyncio.sleep(poll_s)


def public(watch: dict[str, Any]) -> dict[str, Any]:
    """What the page sees about a watch."""
    return {"holdId": watch["hold_id"], "partner": watch["partner"], "partnerName": ops.partner_name(watch["partner"]),
            "summary": watch["summary"], "priceLabel": watch["price_label"], "confirmUrl": watch["confirm_url"],
            "status": watch["status"], "ref": watch.get("ref"), "undoId": watch.get("undo_id"),
            "createdAt": watch["created_at"]}
