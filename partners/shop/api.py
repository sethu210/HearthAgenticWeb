"""Shop partner REST routes and pages (SHP-API-001, SHP-PAGE-001/002, ARC-HITL-002).

Same-origin JSON only; the shared gateway guard enforces Origin and content type on
writes (PLT-SEC-013). Refusals are HTTP 400 ({ok:false, reason}), unknown holds and
orders 404 (the booking template's helpers). Logs never include form values (PLT-PRIV-004).

The page keeps its basket in the browser and prices it with POST /api/price, so the shop
needs no basket session (T-502). Stock is only reserved by a hold or an order.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from common.env import provider_host
from partners.booking.api import _body, _reply
from partners.booking.api import page as booking_page
from partners.shop import engine
from partners.shop.site import SITES_DIR
from partners.shop.store import ShopStore

WEB_DIR = Path(__file__).resolve().parent / "web"


def page(name: str, site: dict, *, assets: str = "/assets", other: tuple[str, str] | None = None) -> str:
    return booking_page(name, site, web_dir=WEB_DIR, assets=assets, other=other)


def install(app: FastAPI, site: dict, store: ShopStore) -> None:
    router = APIRouter()
    app.state.store = store
    theme = SITES_DIR / site["id"] / "theme.css"

    async def with_body(request: Request, handler) -> JSONResponse:
        body = await _body(request)
        if body is None:
            return JSONResponse({"ok": False, "reason": "bad_json"}, status_code=400)
        return _reply(handler(body))

    @router.get("/api/info")
    async def info() -> JSONResponse:
        return JSONResponse({**engine.get_info(site), "providerHost": provider_host()})

    @router.post("/api/search")
    async def search(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: engine.search(site, store, body))

    @router.get("/api/delivery-slots")
    async def slots(fromDate: str | None = None) -> JSONResponse:  # noqa: N803 (API name)
        return _reply(engine.delivery_slots(site, store, {"fromDate": fromDate}))

    @router.post("/api/price")
    async def price(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: engine.price_lines(site, store, body))

    @router.post("/api/order")
    async def order(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: engine.place_order(site, store, body))

    @router.get("/api/holds/{hold_id}")
    async def hold_status(hold_id: str) -> JSONResponse:
        # Also called by Hearth's gateway, server to server (ARC-HITL-003). No personal data.
        return _reply(engine.hold_status(store, hold_id))

    @router.post("/api/holds/{hold_id}/confirm")
    async def confirm(hold_id: str, request: Request) -> JSONResponse:
        return await with_body(request, lambda body: engine.confirm_hold(site, store, hold_id, body))

    @router.post("/api/holds/{hold_id}/decline")
    async def decline(hold_id: str, request: Request) -> JSONResponse:
        return await with_body(request, lambda body: engine.decline_hold(store, hold_id))

    @router.post("/api/lookup")
    async def lookup(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: engine.lookup(store, body.get("orderNo"), body.get("postcode")))

    @router.get("/")
    async def index() -> HTMLResponse:
        return HTMLResponse(page("index.html", site))

    @router.get("/confirm")
    async def confirm_page() -> HTMLResponse:
        return HTMLResponse(page("confirm.html", site), headers={"Cache-Control": "no-store"})

    @router.get("/theme.css")
    async def theme_css():
        if theme.exists():
            return FileResponse(theme, media_type="text/css")
        return HTMLResponse("", media_type="text/css")

    app.include_router(router)
    app.mount("/assets", StaticFiles(directory=WEB_DIR / "assets"), name="assets")
