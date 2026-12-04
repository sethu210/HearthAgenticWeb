"""Shared site gateway (ARC-TOP-002, ARC-CHAT-001/003, PLT-SEC-010..013).

Each site's FastAPI app is built with create_gateway(). It serves the site's static
web folder plus /common, a /health route, and /api/chat, which proxies to the site's
neuro-san network and streams the reply to the browser as server-sent events.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from common.cards import extract_cards, partner_directory, tidy_text
from common.config import REPO_ROOT, get_site, load_config, server_url, site_origin

log = logging.getLogger("gateway")

COMMON_WEB = REPO_ROOT / "common" / "web"
MAX_CHAT_CHARS = 4000            # PLT-SEC-012
MAX_BODY_BYTES = 64 * 1024       # PLT-SEC-012 (routes may raise their own limit)
MAX_SESSIONS = 200
CHAT_TIMEOUT_S = 150.0
FINAL_TYPE = "AGENT_FRAMEWORK"

SECURITY_HEADERS = {             # PLT-SEC-011
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

SlyDataProvider = Callable[[Request], dict[str, Any]]


class ChatObserver:
    """Hook around one chat turn: start(turn_id) before it, finish(token) after it returns
    extra SSE events [(event, data)], and cards(token) adds cards to the answer. Hearth uses
    it to report assistant writes (Undo) and to add confirm/allow cards from what its relay
    actually recorded (not from model text)."""

    def start(self, turn_id: str) -> Any:
        return None

    def finish(self, token: Any) -> list[tuple[str, dict[str, Any]]]:
        return []

    def cards(self, token: Any) -> list[dict[str, Any]]:
        return []


def refuse(http_status: int, reason: str, **extra: Any) -> JSONResponse:
    return JSONResponse({"ok": False, "reason": reason, **extra}, status_code=http_status)


class ChatSessions:
    """chat_context per sessionId (in memory) and one in-flight chat per session."""

    def __init__(self, limit: int = MAX_SESSIONS) -> None:
        self.limit = limit
        self.contexts: OrderedDict[str, dict] = OrderedDict()
        self.in_flight: set[str] = set()

    def get(self, session_id: str) -> dict | None:
        return self.contexts.get(session_id)

    def put(self, session_id: str, context: dict) -> None:
        self.contexts[session_id] = context
        self.contexts.move_to_end(session_id)
        while len(self.contexts) > self.limit:
            self.contexts.popitem(last=False)


def sse(event: str, data: dict[str, Any]) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode("utf-8")


def create_gateway(
    site_id: str,
    web_dir: Path | None,
    *,
    config: dict | None = None,
    sly_data_provider: SlyDataProvider | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    index_html: Callable[[], str] | None = None,
    setup: Callable[[FastAPI], None] | None = None,
    cards: bool = False,
    observer: ChatObserver | None = None,
    lifespan: Any = None,
) -> FastAPI:
    """Build a site gateway. `transport` lets tests replace the neuro-san server.
    `setup(app)` adds site routes (REST) before the static mounts, which match everything."""
    config = config or load_config()
    site = get_site(config, site_id)
    origin = site_origin(config, site)
    upstream = server_url(config, site["server"])
    network = site["network"]
    sessions = ChatSessions()
    partners = partner_directory(config) if cards else {}

    app = FastAPI(title=f"{site['name']} gateway", docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.state.site = site
    app.state.origin = origin
    app.state.sessions = sessions

    def client(timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=upstream, timeout=timeout, transport=transport)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            # PLT-SEC-013: same-origin JSON POSTs only (CSRF guard).
            if request.headers.get("origin") != origin:
                return _with_headers(refuse(403, "bad_origin"))
            if not request.headers.get("content-type", "").startswith("application/json"):
                return _with_headers(refuse(415, "json_required"))
            length = request.headers.get("content-length")
            limit = getattr(request.app.state, "body_limits", {}).get(request.url.path, MAX_BODY_BYTES)
            if length is not None and int(length) > limit:
                return _with_headers(refuse(413, "body_too_large"))
        response = await call_next(request)
        return _with_headers(response)

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "site": site_id, "network": network,
                "assistant": "up" if await _server_up() else "down"}

    async def _server_up() -> bool:
        try:
            async with client(1.0) as http:   # Windows takes ~2 s to refuse a closed port
                response = await http.get("/api/v1/list")
            return response.status_code == 200
        except httpx.HTTPError:
            return False

    @app.post("/api/chat")
    async def chat(request: Request):
        try:
            body = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return refuse(400, "bad_json")
        if not isinstance(body, dict):
            return refuse(400, "bad_json")
        text = body.get("text")
        session_id = body.get("sessionId")
        if not isinstance(text, str) or not text.strip():
            return refuse(400, "text_required", field="text")
        if len(text) > MAX_CHAT_CHARS:
            return refuse(400, "text_too_long", field="text", max=MAX_CHAT_CHARS)
        if not isinstance(session_id, str) or not 8 <= len(session_id) <= 64:
            return refuse(400, "session_required", field="sessionId")
        if session_id in sessions.in_flight:
            return refuse(429, "chat_in_progress")

        sly_data = sly_data_provider(request) if sly_data_provider else {}
        turn_id = uuid.uuid4().hex
        if observer:
            sly_data["turn_id"] = turn_id          # lets the relay tag what this turn did
        payload: dict[str, Any] = {"user_message": {"text": text}, "sly_data": sly_data}
        context = sessions.get(session_id)
        if context:
            payload["chat_context"] = context

        token = observer.start(turn_id) if observer else None     # before the turn can write anything
        http = client(CHAT_TIMEOUT_S)
        try:
            upstream_request = http.build_request(
                "POST", f"/api/v1/{network}/streaming_chat", json=payload)
            upstream_response = await http.send(upstream_request, stream=True)
        except httpx.HTTPError as error:
            await http.aclose()
            log.warning("assistant offline for %s: %s", site_id, type(error).__name__)
            return refuse(503, "assistant_offline")
        if upstream_response.status_code != 200:
            status = upstream_response.status_code
            await upstream_response.aclose()
            await http.aclose()
            log.warning("upstream %s returned %s", network, status)
            return refuse(502, "assistant_error", status=status)

        sessions.in_flight.add(session_id)
        return StreamingResponse(
            _relay(upstream_response, http, session_id, token),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store"},
        )

    async def _relay(response: httpx.Response, http: httpx.AsyncClient,
                     session_id: str, token: Any = None) -> AsyncIterator[bytes]:
        answer: str | None = None
        try:
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                try:
                    message = json.loads(line).get("response") or {}
                except (json.JSONDecodeError, AttributeError):
                    continue
                kind = message.get("type")
                text = message.get("text") or ""
                if kind == FINAL_TYPE:
                    answer = text
                    if message.get("chat_context"):
                        sessions.put(session_id, message["chat_context"])
                elif text:
                    yield sse("progress", {"type": kind, "text": text[:500],
                                           "origin": _origin_name(message)})
            if observer:
                for event, data in observer.finish(token):
                    yield sse(event, data)
            if answer is None:
                yield sse("error", {"reason": "no_answer"})
            elif cards:
                text, found = extract_cards(answer, partners)
                if observer:
                    found = merge_cards(found, observer.cards(token), partners)
                yield sse("answer", {"text": tidy_text(text, found), "cards": found})
            else:
                yield sse("answer", {"text": tidy_text(answer, [])})
        except httpx.HTTPError:
            yield sse("error", {"reason": "assistant_disconnected"})
        finally:
            sessions.in_flight.discard(session_id)
            await response.aclose()
            await http.aclose()

    @app.post("/api/chat/reset")
    async def reset(request: Request):
        body = await request.json()
        session_id = body.get("sessionId") if isinstance(body, dict) else None
        if isinstance(session_id, str):
            sessions.contexts.pop(session_id, None)
        return {"ok": True}

    if setup is not None:
        setup(app)
    app.mount("/common", StaticFiles(directory=COMMON_WEB), name="common")
    if index_html is not None:
        from fastapi.responses import HTMLResponse

        @app.get("/")
        async def index() -> HTMLResponse:
            return HTMLResponse(index_html())
    if web_dir is not None:
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="site")
    return app


def merge_cards(found: list[dict], extra: list[dict], partners: dict) -> list[dict]:
    """Observer cards win over model-written confirm/allow cards for the same hold or partner;
    extra cards go through the same validation (common.cards)."""
    from common.cards import MAX_CARDS, validate_card

    checked = [c for c in (validate_card(card, partners) for card in extra) if c]
    holds = {c["holdId"] for c in checked if c["type"] == "confirm"}
    allows = {c["partner"] for c in checked if c["type"] == "allow"}
    if holds:            # a real hold exists: drop model-written confirm cards (they may be stale)
        found = [c for c in found if c["type"] != "confirm"]
    found = [c for c in found if not (c["type"] == "allow" and c["partner"] in allows)]
    return (checked + found)[:MAX_CARDS]


def _origin_name(message: dict) -> str | None:
    origin = message.get("origin")
    if isinstance(origin, list) and origin:
        last = origin[-1]
        if isinstance(last, dict):
            return last.get("tool")
    return None


def _with_headers(response):
    for key, value in SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)
    return response
