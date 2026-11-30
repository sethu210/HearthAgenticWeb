"""Booking partner REST routes and pages (BKG-API-001, BKG-PAGE-001/003, ARC-HITL-002).

Same-origin JSON only; the shared gateway guard enforces Origin and content type on
writes (PLT-SEC-013). Refusals are HTTP 400 ({ok:false, reason}), unknown holds and
bookings 404. Logs never include form values (PLT-PRIV-004).
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from common.env import provider_host
from partners.booking import engine
from partners.booking.site import SITES_DIR
from partners.booking.store import BookingStore

WEB_DIR = Path(__file__).resolve().parent / "web"
BANNER = ("Demo site: {name} is a fictional business made for a hackathon demo. "
          "Nothing is booked, sold or delivered.")        # PLT-DEMO-001
NOT_FOUND = {"hold_unknown", "not_found"}


def _reply(result: dict[str, Any]) -> JSONResponse:
    if result.get("ok"):
        return JSONResponse(result)
    return JSONResponse(result, status_code=404 if result.get("reason") in NOT_FOUND else 400)


async def _body(request: Request) -> dict[str, Any] | None:
    try:
        body = await request.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def page(name: str, site: dict, *, web_dir: Path = WEB_DIR, assets: str = "/assets",
         other: tuple[str, str] | None = None) -> str:
    """Fill the page shell's few placeholders server-side, so the banner shows without JS.
    `other` is a (href, text) link to the other half of a booking+shop site (Paws)."""
    text = (web_dir / name).read_text(encoding="utf-8")
    values = {"{{NAME}}": site["name"], "{{TAGLINE}}": site["tagline"],
              "{{BANNER}}": BANNER.format(name=site["name"]), "{{PHONE}}": site["phone"], "{{ASSETS}}": assets}
    for key, value in values.items():
        text = text.replace(key, html.escape(value))
    nav = f' <a href="{html.escape(other[0])}">{html.escape(other[1])}</a>' if other else ""
    return text.replace("{{OTHER_NAV}}", nav)


def install(app: FastAPI, site: dict, store: BookingStore) -> None:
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

    @router.post("/api/slots")
    async def slots(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: engine.find_slots(site, store, body))

    @router.post("/api/book")
    async def book(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: engine.book(site, store, body))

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
        return await with_body(request, lambda body: engine.lookup(store, body.get("ref"), body.get("lastName")))

    @router.post("/api/cancel")
    async def cancel(request: Request) -> JSONResponse:
        return await with_body(request, lambda body: engine.cancel(store, body.get("ref"), body.get("lastName")))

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
