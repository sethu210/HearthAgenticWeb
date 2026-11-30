"""Hearth gateway (HUB-ARCH-002).

Run: uvicorn --factory hearth.gateway:create_app --host 127.0.0.1 --port 8080
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request

from common.gateway import ChatObserver, create_gateway
from hearth import api, ops, watcher
from hearth.store import DEFAULT_DB, HOUSEHOLD_ID, Store

WEB_DIR = Path(__file__).resolve().parent / "web"


def sly_data_for(store: Store):
    def provider(request: Request) -> dict:
        """ARC-NET-004: set by the gateway, never by the model. The gateway adds turn_id."""
        return {"household_id": HOUSEHOLD_ID, "allowed_partners": ops.allowed_partners(store, HOUSEHOLD_ID)}
    return provider


class HearthObserver(ChatObserver):
    """After a chat turn:
    - HUB-OPS-003: report the assistant's writes so the page shows Undo;
    - ARC-HITL-002: a confirm card for each hold the relay verified in this turn;
    - HUB-PRIV-004: an allow card for each partner the relay refused as not_allowed."""

    def __init__(self, store: Store) -> None:
        self.store = store

    def start(self, turn_id: str) -> dict[str, Any]:
        doc = self.store.load(HOUSEHOLD_ID)
        return {"turn": turn_id, "undo": {u["id"] for u in doc["undo"]} if doc else set()}

    def finish(self, token: dict[str, Any]) -> list[tuple[str, dict]]:
        doc = self.store.load(HOUSEHOLD_ID)
        new = [{"undoId": u["id"], "label": u["label"]} for u in (doc or {}).get("undo", [])
               if u["id"] not in token["undo"]]
        return [("changes", {"items": new})] if new else []

    def cards(self, token: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for watch in reversed(self.store.watches(HOUSEHOLD_ID, turn_id=token["turn"], limit=3)):
            out.append({"type": "confirm", "partner": watch["partner"], "holdId": watch["hold_id"],
                        "summary": watch["summary"], "priceLabel": watch["price_label"],
                        "confirmUrl": watch["confirm_url"]})
        doc = self.store.load(HOUSEHOLD_ID) or {}
        refused = {r["partner"] for r in doc.get("receipt", [])
                   if r.get("turn") == token["turn"] and r.get("reason") == "not_allowed"}
        allowed = set(doc.get("allowedPartners") or [])
        out += [{"type": "allow", "partner": p} for p in sorted(refused - allowed)]
        return out


def create_app(*, db_path: Path | str | None = None, watch: bool = True, **kwargs) -> FastAPI:
    store = Store(db_path or os.environ.get("HEARTH_DB") or DEFAULT_DB)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(watcher.run_forever(store)) if watch else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    return create_gateway("hearth", WEB_DIR, sly_data_provider=sly_data_for(store),
                          setup=lambda app: api.install(app, store, HOUSEHOLD_ID),
                          cards=True, observer=HearthObserver(store), lifespan=lifespan, **kwargs)
