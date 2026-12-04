"""ARC-HITL-003, ARC-PRIV-003, T-404: the hold watcher logs confirmed bookings with Undo."""

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from hearth import ops, watcher
from hearth.gateway import create_app
from hearth.store import Store
from tests.hearth.conftest import TODAY

HOLD = "0123456789abcdef0123456789abcdef"
ORIGIN = "http://127.0.0.1:8080"


@pytest.fixture
def db(isolated_hearth_db):
    store = Store(isolated_hearth_db)
    ops.load_demo(store, "default", TODAY)
    store.add_watch({"holdId": HOLD, "householdId": "default", "partner": "dental", "recordId": "c1",
                     "turnId": "turn-1", "summary": "Check-up, Child (under 18): Thu 10 Dec 2026 16:15–16:35",
                     "priceLabel": "£0.00", "confirmUrl": f"http://127.0.0.1:8101/confirm?hold={HOLD}",
                     "dateIso": "2026-12-10"})
    return store


def partner(status: dict | None, code: int = 200, fail: bool = False):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if fail:
            raise httpx.ConnectError("down", request=request)
        return httpx.Response(code, json=status or {"ok": False, "reason": "hold_unknown"})
    return handler, calls


def run(db, handler, now=None):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await watcher.check_once(db, http, now=now)
    return asyncio.run(go())


CONFIRMED = {"ok": True, "status": "confirmed", "ref": "HFD-4821", "dateIso": "2026-12-10",
             "summary": "Check-up, Child (under 18): Thu 10 Dec 2026 16:15–16:35", "priceLabel": "£0.00"}


def test_arc_hitl_003_confirmed_is_logged_with_undo(db):
    handler, calls = partner(CONFIRMED)
    changed = run(db, handler)
    assert calls[0].url == f"http://127.0.0.1:8101/api/holds/{HOLD}"
    assert changed[0]["status"] == "confirmed" and changed[0]["ref"] == "HFD-4821"
    doc = db.load("default")
    booking = doc["bookings"][-1]
    assert booking == {"id": booking["id"], "provider": "dental", "ref": "HFD-4821",
                       "summary": "Check-up, Child (under 18): Thu 10 Dec 2026 16:15–16:35", "date": "2026-12-10"}
    assert next(c for c in doc["checkups"] if c["id"] == "c1")["bookedFor"] == "2026-12-10"
    assert doc["receipt"][-1]["ref"] == "HFD-4821" and doc["receipt"][-1]["holdId"] == HOLD
    watch = db.watches("default")[0]
    assert watch["status"] == "confirmed" and watch["undo_id"] == doc["undo"][-1]["id"]
    assert doc["undo"][-1]["label"] == "Booked at Harrowmere Family Dental (HFD-4821)"
    assert ops.undo(db, "default", watch["undo_id"])["ok"]                    # Undo removes it again
    after = db.load("default")
    assert booking["id"] not in {b["id"] for b in after["bookings"]}
    assert next(c for c in after["checkups"] if c["id"] == "c1")["bookedFor"] is None
    assert run(db, handler) == []                                             # no longer watched


def test_arc_hitl_003_logged_once(db):
    handler, _ = partner(CONFIRMED)
    run(db, handler)
    db.update_watch(HOLD, status="held")                                     # as if seen again
    run(db, handler)
    assert [b["ref"] for b in db.load("default")["bookings"]].count("HFD-4821") == 1


@pytest.mark.parametrize("status, code, expected", [
    ({"ok": True, "status": "declined"}, 200, "declined"),
    ({"ok": True, "status": "expired"}, 200, "expired"),
    (None, 404, "expired"),
])
def test_arc_hitl_003_declined_or_expired_logs_nothing(db, status, code, expected):
    before = db.load("default")["bookings"]
    handler, _ = partner(status, code)
    assert run(db, handler)[0]["status"] == expected
    assert db.load("default")["bookings"] == before
    assert db.watches("default")[0]["status"] == expected


def test_arc_hitl_003_still_held_then_gives_up(db):
    handler, _ = partner({"ok": True, "status": "held"})
    assert run(db, handler) == [] and db.watches("default")[0]["status"] == "held"
    down, _ = partner(None, fail=True)
    assert run(db, down) == []                                               # not yet past the limit
    later = datetime.now(timezone.utc) + timedelta(minutes=13)
    assert run(db, down, now=later)[0]["status"] == "unknown"
    assert all(b.get("ref") != "HFD-4821" for b in db.load("default")["bookings"])


def test_arc_priv_003_only_ref_date_service_kept(db):
    handler, _ = partner({**CONFIRMED, "name": "Robin Ashdown", "email": "robin@mail.example"})
    run(db, handler)
    text = str(db.load("default")) + str(db.watches("default"))
    assert "Robin" not in text and "robin@mail.example" not in text


def test_t404_page_sees_holds(db):
    client = TestClient(create_app(watch=False), base_url=ORIGIN)
    holds = client.get("/api/holds").json()["holds"]
    assert holds[0]["holdId"] == HOLD and holds[0]["status"] == "held"
    assert holds[0]["partnerName"] == "Harrowmere Family Dental"
    handler, _ = partner(CONFIRMED)
    run(db, handler)
    hold = client.get("/api/holds").json()["holds"][0]
    assert hold["status"] == "confirmed" and hold["ref"] == "HFD-4821" and hold["undoId"]


def test_hub_priv_004_partner_routes():
    client = TestClient(create_app(watch=False), base_url=ORIGIN)
    client.post("/api/demo", json={}, headers={"Origin": ORIGIN})
    partners = client.get("/api/partners").json()["partners"]
    dental = next(p for p in partners if p["id"] == "dental")
    assert dental["allowed"] is False and dental["built"] and "Check-up" in dental["services"]
    ok = client.post("/api/partners/allow", json={"partner": "dental", "allowed": True}, headers={"Origin": ORIGIN})
    assert ok.json()["allowedPartners"] == ["dental"]
    assert client.post("/api/partners/allow", json={"partner": "x"}, headers={"Origin": ORIGIN}).status_code == 400
    assert client.post("/api/partners/allow", json={"partner": "dental"}).status_code == 403   # CSRF guard


def test_t504_confirmed_order_is_logged_as_ordered(db):
    db.add_watch({"holdId": "f" * 32, "householdId": "default", "partner": "larder", "recordId": None,
                  "turnId": "turn-2", "summary": "Groceries, 9 items: delivery Tue 1 Dec 2026 16:00–18:00",
                  "priceLabel": "£38.20", "confirmUrl": "http://127.0.0.1:8102/confirm?hold=" + "f" * 32,
                  "dateIso": "2026-12-01"})
    order = {"ok": True, "kind": "order", "status": "confirmed", "ref": "HLA-48213", "dateIso": "2026-12-01",
             "summary": "Groceries, 9 items: delivery Tue 1 Dec 2026 16:00–18:00", "priceLabel": "£38.20"}

    def handler(request):
        return httpx.Response(200, json=order if "8102" in str(request.url) else {"ok": True, "status": "held"})
    run(db, handler)
    doc = db.load("default")
    assert doc["bookings"][-1]["provider"] == "larder" and doc["bookings"][-1]["date"] == "2026-12-01"
    assert doc["undo"][-1]["label"] == "Ordered at Harrowmere Larder (HLA-48213)"
    assert doc["receipt"][-1]["responseText"].startswith("Ordered: Groceries")


def test_hub_priv_004_larder_is_built():
    larder = next(p for p in ops.providers() if p["id"] == "larder")
    assert larder["built"] and "Fruit and veg" in larder["services"]
