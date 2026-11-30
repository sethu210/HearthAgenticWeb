"""Hearth REST routes (HUB-OPS-001/002, HUB-DATA-003, HUB-ARCH-003).

All routes are same-origin JSON (the gateway guard enforces Origin and content type on
writes). Each returns the operation's result; refusals are HTTP 400 with {ok:false, reason}.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse, Response

from common.env import provider_host
from hearth import ops, watcher
from hearth.store import Store

CSV_LIMIT = 2 * 1024 * 1024          # HUB-UI-003 CSV paste/upload
IMPORT_LIMIT = 8 * 1024 * 1024       # HUB-DATA-003 JSON import
SAVE_TX_LIMIT = 4 * 1024 * 1024


def _reply(result: dict[str, Any]) -> JSONResponse:
    if result.get("ok"):
        return JSONResponse(result)
    status = 404 if result.get("reason") == "no_household" else 400
    return JSONResponse(result, status_code=status)


async def _body(request: Request) -> dict[str, Any] | None:
    try:
        body = await request.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None



def install(app: FastAPI, store: Store, household_id: str) -> None:
    router = APIRouter(prefix="/api")
    hid = household_id
    limits = getattr(app.state, "body_limits", {})
    limits.update({"/api/money/csv/preview": CSV_LIMIT, "/api/import": IMPORT_LIMIT,
                   "/api/money/transactions": SAVE_TX_LIMIT})
    app.state.body_limits = limits
    app.state.store = store

    async def with_body(request: Request, handler) -> JSONResponse:
        body = await _body(request)
        if body is None:
            return JSONResponse({"ok": False, "reason": "bad_json"}, status_code=400)
        return _reply(handler(body))

    @router.get("/info")
    async def info() -> dict[str, Any]:
        return {"ok": True, "providerHost": provider_host(), "household": store.exists(hid)}

    @router.get("/state")
    async def state():
        return _reply(ops.get_state(store, hid))

    @router.get("/today")
    async def today():
        return _reply(ops.today_view(store, hid))

    @router.get("/agenda")
    async def agenda(start: str | None = None, days: int = 14):
        return _reply(ops.agenda_view(store, hid, start, days))

    @router.get("/money")
    async def money():
        return _reply(ops.money_view(store, hid))

    @router.get("/overview")
    async def overview():
        return _reply(ops.get_overview(store, hid))

    @router.get("/records/{section}")
    async def records(section: str):
        return _reply(ops.get_records(store, hid, section))

    @router.post("/records/{section}")
    async def upsert(section: str, request: Request):
        return await with_body(request, lambda b: ops.upsert_record(store, hid, section, b.get("record")))

    @router.post("/records/{section}/delete")
    async def delete(section: str, request: Request):
        return await with_body(request, lambda b: ops.delete_record(store, hid, section, b.get("id")))

    @router.post("/value/{name}")
    async def set_value(name: str, request: Request):
        return await with_body(request, lambda b: ops.set_value(store, hid, name, b.get("value")))

    @router.post("/update")
    async def update(request: Request):
        return await with_body(request, lambda b: ops.update_record(store, hid, b, page=True))

    @router.post("/undo")
    async def undo(request: Request):
        return await with_body(request, lambda b: ops.undo(store, hid, b.get("undoId")))

    @router.post("/money/csv/preview")
    async def csv_preview(request: Request):
        return await with_body(request, lambda b: ops.import_transactions_csv(store, hid, b.get("text")))

    @router.post("/money/transactions")
    async def save_transactions(request: Request):
        return await with_body(request, lambda b: ops.save_transactions(store, hid, b.get("transactions")))

    @router.post("/money/transactions/clear")
    async def clear_transactions(request: Request):
        return await with_body(request, lambda b: ops.clear_transactions(store, hid))

    @router.post("/money/override")
    async def override(request: Request):
        return await with_body(request, lambda b: ops.set_category_override(
            store, hid, b.get("desc"), b.get("category")))

    @router.post("/money/meter")
    async def meter(request: Request):
        return await with_body(request, lambda b: ops.add_meter_reading(store, hid, b.get("reading")))

    @router.get("/export")
    async def export():
        result = ops.export_doc(store, hid)
        if not result["ok"]:
            return _reply(result)
        response = JSONResponse(result["doc"])
        response.headers["Content-Disposition"] = 'attachment; filename="hearth-export.json"'
        return response

    @router.get("/calendar.ics")
    async def calendar():
        result = ops.ics_export(store, hid)
        if not result["ok"]:
            return _reply(result)
        return Response(result["ics"], media_type="text/calendar; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="hearth-reminders.ics"'})

    @router.post("/import")
    async def import_(request: Request):
        return await with_body(request, lambda b: ops.import_doc(store, hid, b.get("doc")))

    @router.post("/demo")
    async def demo(request: Request):
        return await with_body(request, lambda b: ops.load_demo(store, hid))

    @router.post("/start-empty")
    async def start_empty(request: Request):
        return await with_body(request, lambda b: ops.start_empty(store, hid))

    @router.post("/receipt/clear")
    async def clear_receipt(request: Request):
        return await with_body(request, lambda b: ops.clear_receipt(store, hid))

    @router.get("/partners")
    async def partners():
        """HUB-PRIV-004 / HUB-UI-007: the directory with each partner's Allowed switch."""
        allowed = set(ops.allowed_partners(store, hid))
        return {"ok": True, "partners": [{**p, "allowed": p["id"] in allowed} for p in ops.providers()]}

    @router.post("/partners/allow")
    async def allow_partner(request: Request):
        return await with_body(request, lambda b: ops.set_partner_allowed(store, hid, b.get("partner"),
                                                                          b.get("allowed", True)))

    @router.get("/holds")
    async def holds():
        """ARC-HITL-003: recent holds and what became of them (the page polls while one is held)."""
        return {"ok": True, "holds": [watcher.public(w) for w in store.watches(hid, limit=20)]}

    @router.post("/delete-all")
    async def delete_all(request: Request):
        body = await _body(request)
        if not body or body.get("confirm") is not True:
            return JSONResponse({"ok": False, "reason": "confirm_required"}, status_code=400)
        result = ops.delete_all(store, hid)
        app.state.sessions.contexts.clear()          # HUB-DATA-003: chat sessions too
        return _reply(result)

    app.include_router(router)
