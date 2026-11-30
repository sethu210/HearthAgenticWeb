"""BKG-API-001, BKG-PAGE-001/003, ARC-CHAT-003, PLT-SEC-013, PLT-DEMO-001: the Dental gateway.

No neuro-san server runs here, so these also show the site works with the assistant down.
"""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from partners.gateway import create_app

ORIGIN = "http://127.0.0.1:8101"
H = {"Origin": ORIGIN}
DETAILS = {"name": "Zed Quillfeather", "email": "zq@mail.example", "phone": "07700 900123", "notes": "Secret note"}


@pytest.fixture
def client():
    return TestClient(create_app("dental"), base_url=ORIGIN)


def next_monday() -> str:
    today = date.today()
    return (today + timedelta(days=7 - today.weekday())).isoformat()


def search(client, **over):
    day = next_monday()
    body = {"serviceId": "check_up", "category": "child", "fromDate": day, "toDate": day, **over}
    return client.post("/api/slots", json=body, headers=H)


def test_plt_demo_001_pages_show_banner(client):
    for path in ("/", "/confirm?hold=0123"):
        response = client.get(path)
        assert response.status_code == 200
        assert "Demo site: Hullbridge Family Dental is a fictional business made for a hackathon demo." in response.text
        assert "default-src 'self'" in response.headers["content-security-policy"]   # PLT-SEC-011
        assert "<script>" not in response.text and "style=" not in response.text    # CSP-safe markup
    assert client.get("/theme.css").headers["content-type"].startswith("text/css")
    assert client.get("/assets/booking.js").status_code == 200
    assert client.get("/assets/confirm.js").status_code == 200


def test_bkg_page_003_confirm_page_wording(client):
    text = client.get("/confirm?hold=x").text
    assert "Book this appointment" in text and "Don't book" in text
    js = client.get("/assets/confirm.js").text
    assert "This hold has expired. Ask again for a new time." in js


def test_arc_chat_003_works_with_assistant_down(client):
    assert client.get("/health").json()["assistant"] == "down"
    info = client.get("/api/info").json()
    assert info["ok"] and info["name"] == "Hullbridge Family Dental" and info["providerHost"]
    slots = search(client).json()["slots"]
    assert slots
    booked = client.post("/api/book", headers=H, json={
        "slotId": slots[0]["slotId"], "serviceId": "check_up", "category": "child",
        "expectedPriceP": slots[0]["priceP"], **DETAILS}).json()
    assert booked["ok"] and booked["ref"].startswith("HFD-")
    found = client.post("/api/lookup", headers=H, json={"ref": booked["ref"], "lastName": "quillfeather"}).json()
    assert found["booking"]["status"] == "booked"
    cancelled = client.post("/api/cancel", headers=H, json={"ref": booked["ref"], "lastName": "Quillfeather"}).json()
    assert cancelled["booking"]["status"] == "cancelled"


def test_bkg_api_001_refusals_are_400_and_404(client):
    response = search(client, serviceId="braces")
    assert response.status_code == 400 and response.json()["reason"] == "unknown_service"
    assert client.get("/api/holds/" + "0" * 32).status_code == 404
    response = client.post("/api/lookup", headers=H, json={"ref": "HFD-0000", "lastName": "x"})
    assert response.status_code == 404
    assert client.post("/api/slots", headers={**H, "Content-Type": "application/json"},
                       content="[1]").json()["reason"] == "bad_json"


def test_plt_sec_013_writes_need_same_origin_json(client):
    assert client.post("/api/slots", json={}).status_code == 403
    assert client.post("/api/book", json={}, headers={"Origin": "http://127.0.0.1:8080"}).status_code == 403
    assert client.post("/api/holds/" + "0" * 32 + "/confirm", content="name=x",
                       headers={**H, "Content-Type": "application/x-www-form-urlencoded"}).status_code == 415


def test_arc_hitl_002_hold_confirm_over_rest(client):
    from partners.booking import engine
    from partners.booking.site import load_site
    from partners.booking.store import BookingStore

    slot = search(client).json()["slots"][0]
    held = engine.hold(load_site("dental"), BookingStore.for_site("dental"),
                       {"slotId": slot["slotId"], "serviceId": "check_up", "category": "child",
                        "expectedPriceP": slot["priceP"]})
    hold_id = held["holdId"]
    status = client.get(f"/api/holds/{hold_id}").json()          # GET: Hearth calls it server to server
    assert status["status"] == "held" and status["resourceLabel"] and status["secondsLeft"] > 590
    bad = client.post(f"/api/holds/{hold_id}/confirm", headers=H, json={**DETAILS, "email": "x"})
    assert bad.status_code == 400 and bad.json()["field"] == "email"
    done = client.post(f"/api/holds/{hold_id}/confirm", headers=H, json=DETAILS).json()
    assert done["ok"]
    status = client.get(f"/api/holds/{hold_id}").json()
    assert status["status"] == "confirmed" and status["ref"] == done["ref"]
    for value in DETAILS.values():
        assert value not in str(status)                          # PLT-PRIV-003
    again = client.post(f"/api/holds/{hold_id}/decline", headers=H, json={})
    assert again.status_code == 400 and again.json()["reason"] == "hold_used"


def test_placeholder_partner_unchanged():
    page = TestClient(create_app("larder"), base_url="http://127.0.0.1:8102").get("/")
    assert page.status_code == 200 and "Hullbridge Larder" in page.text
