"""Booking+shop partner routes (PTN-5 Paws): both templates on one gateway.

The booking pages stay at / and /confirm, and the shop pages are at /shop and /shop/confirm.
Both templates' state is in one database (the shop's tables are named so they don't
clash). The shared routes dispatch:
  GET  /api/info                   booking info, with the shop's under "shop"
  GET  /api/holds/{id}             whichever template holds it (a shop hold says
                                   confirmPath "/shop/confirm", so Hearth links to the right page)
  POST /api/holds/{id}/confirm|decline   the same
  POST /api/lookup                 {orderNo, postcode} is an order, {ref, lastName} a booking
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from common.env import provider_host
from partners.booking import engine as booking
from partners.booking.api import WEB_DIR as BOOKING_WEB
from partners.booking.api import _body, _reply, page
from partners.booking.site import SITES_DIR
from partners.booking.store import BookingStore
from partners.shop import engine as shop
from partners.shop.api import WEB_DIR as SHOP_WEB
from partners.shop.site import SHOP_PATH
from partners.shop.store import ShopStore


def _is_shop_hold(bstore: BookingStore, hold_id: str) -> bool:
    return booking.hold_status(bstore, hold_id).get("reason") == "hold_unknown"


def install(app: FastAPI, bsite: dict, ssite: dict, path: Path | str) -> None:
    bstore, sstore = BookingStore(path), ShopStore(path)
    app.state.store = bstore
    router = APIRouter()
    theme = SITES_DIR / bsite["id"] / "theme.css"
    shop_link, booking_link = (SHOP_PATH, "Pet shop"), ("/", "Boarding and grooming")

    async def with_body(request: Request, handler) -> JSONResponse:
        body = await _body(request)
        if body is None:
            return JSONResponse({"ok": False, "reason": "bad_json"}, status_code=400)
        return _reply(handler(body))

    @router.get("/api/info")
    async def info() -> JSONResponse:
        return JSONResponse({**booking.get_info(bsite), "shop": shop.get_info(ssite), "providerHost": provider_host()})

    # booking
    @router.post("/api/slots")
    async def slots(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: booking.find_slots(bsite, bstore, body))

    @router.post("/api/book")
    async def book(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: booking.book(bsite, bstore, body))

    @router.post("/api/cancel")
    async def cancel(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: booking.cancel(bstore, body.get("ref"), body.get("lastName")))

    # shop
    @router.post("/api/search")
    async def search(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: shop.search(ssite, sstore, body))

    @router.get("/api/delivery-slots")
    async def delivery(fromDate: str | None = None) -> JSONResponse:  # noqa: N803 (API name)
        return _reply(shop.delivery_slots(ssite, sstore, {"fromDate": fromDate}))

    @router.post("/api/price")
    async def price(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: shop.price_lines(ssite, sstore, body))

    @router.post("/api/order")
    async def order(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: shop.place_order(ssite, sstore, body))

    # shared
    @router.post("/api/lookup")
    async def lookup(request: Request) -> JSONResponse:
        def handle(body: dict) -> dict:
            if "orderNo" in body:
                return shop.lookup(sstore, body.get("orderNo"), body.get("postcode"))
            return booking.lookup(bstore, body.get("ref"), body.get("lastName"))
        return await with_body(request, handle)

    @router.get("/api/holds/{hold_id}")
    async def hold_status(hold_id: str) -> JSONResponse:
        result = booking.hold_status(bstore, hold_id)
        if result.get("reason") == "hold_unknown":
            result = shop.hold_status(sstore, hold_id)
            if result.get("ok"):
                result["confirmPath"] = f"{SHOP_PATH}/confirm"
        return _reply(result)

    @router.post("/api/holds/{hold_id}/confirm")
    async def confirm(hold_id: str, request: Request) -> JSONResponse:
        if _is_shop_hold(bstore, hold_id):
            return await with_body(request, lambda body: shop.confirm_hold(ssite, sstore, hold_id, body))
        return await with_body(request, lambda body: booking.confirm_hold(bsite, bstore, hold_id, body))

    @router.post("/api/holds/{hold_id}/decline")
    async def decline(hold_id: str, request: Request) -> JSONResponse:
        if _is_shop_hold(bstore, hold_id):
            return await with_body(request, lambda body: shop.decline_hold(sstore, hold_id))
        return await with_body(request, lambda body: booking.decline_hold(bstore, hold_id))

    # pages
    @router.get("/")
    async def index() -> HTMLResponse:
        return HTMLResponse(page("index.html", bsite, other=shop_link))

    @router.get("/confirm")
    async def confirm_page() -> HTMLResponse:
        return HTMLResponse(page("confirm.html", bsite), headers={"Cache-Control": "no-store"})

    @router.get(SHOP_PATH)
    async def shop_index() -> HTMLResponse:
        return HTMLResponse(page("index.html", ssite, web_dir=SHOP_WEB, assets=f"{SHOP_PATH}/assets",
                                 other=booking_link))

    @router.get(f"{SHOP_PATH}/confirm")
    async def shop_confirm_page() -> HTMLResponse:
        return HTMLResponse(page("confirm.html", ssite, web_dir=SHOP_WEB, assets=f"{SHOP_PATH}/assets"),
                            headers={"Cache-Control": "no-store"})

    @router.get("/theme.css")
    async def theme_css():
        if theme.exists():
            return FileResponse(theme, media_type="text/css")
        return HTMLResponse("", media_type="text/css")

    app.include_router(router)
    app.mount(f"{SHOP_PATH}/assets", StaticFiles(directory=SHOP_WEB / "assets"), name="shop-assets")
    app.mount("/assets", StaticFiles(directory=BOOKING_WEB / "assets"), name="assets")
