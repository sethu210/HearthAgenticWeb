"""SHP-API-001, SHP-PAGE-001/002, SHP-ACT, ARC-PARTNER-002, ARC-CHAT-003, PLT-SEC-013: the Larder
gateway and coded tools.

No neuro-san server runs here, so these also show the shop works with the assistant down.
"""

import re

import pytest
from fastapi.testclient import TestClient

from partners.gateway import create_app
from partners.shop.coded_tools import shop_tools as base

ORIGIN = "http://127.0.0.1:8102"
H = {"Origin": ORIGIN}
DETAILS = {"name": "Zed Quillfeather", "address": "1 Fictional Row", "postcode": "ZZ99 9ZZ", "phone": "07700 900123",
           "notes": "Secret note"}
LINES = [{"productId": "olive_oil_500ml", "qty": 4}, {"productId": "passata_500g", "qty": 2}]    # £19.90


class Search(base.SearchProducts):
    site_id = "larder"


class Slots(base.GetDeliverySlots):
    site_id = "larder"


class Price(base.PriceBasket):
    site_id = "larder"


class Hold(base.HoldBasket):
    site_id = "larder"


class Info(base.GetShopInfo):
    site_id = "larder"


@pytest.fixture
def client():
    return TestClient(create_app("larder"), base_url=ORIGIN)


def test_plt_demo_001_pages_show_banner(client):
    for path in ("/", "/confirm?hold=0123"):
        response = client.get(path)
        assert response.status_code == 200
        assert "Demo site: Harrowmere Larder is a fictional business made for a hackathon demo." in response.text
        assert "default-src 'self'" in response.headers["content-security-policy"]
        assert "<script>" not in response.text and "style=" not in response.text
    page = client.get("/").text
    for part in ("Find my order", "Pick a delivery slot", "Postcode", "Free from", "Ask Harrowmere Larder"):
        assert part in page                                                        # SHP-PAGE-001
    assert "card number" not in page.lower()                                       # PLT-DEMO-003
    confirm = client.get("/confirm?hold=x").text
    assert "Place order" in confirm and "Don't order" in confirm                   # SHP-PAGE-002
    for asset in ("/assets/shop.js", "/assets/confirm.js", "/assets/dom.js", "/common/partner-dom.js",
                  "/common/partner.css", "/theme.css"):
        assert client.get(asset).status_code == 200, asset


def test_shp_act_002_rest_and_tool_parity(client):
    args = {"terms": ["penne", "cheese"], "freeFrom": ["milk"]}
    rest = client.post("/api/search", json=args, headers=H).json()
    assert rest == Search().invoke_sync(args, {}) and rest["results"]


def test_shp_act_003_rest_and_tool_parity(client):
    assert client.get("/api/delivery-slots").json() == Slots().invoke_sync({"fromDate": None}, {})


def test_shp_api_001_checkout_on_the_page(client):
    priced = client.post("/api/price", json={"lines": LINES}, headers=H).json()
    assert priced["totalP"] == 1990 + 350 and "basketId" not in priced
    slot = client.get("/api/delivery-slots").json()["slots"][0]["slotId"]
    order = {"lines": LINES, "slotId": slot, "expectedTotalP": priced["totalP"], **DETAILS}
    done = client.post("/api/order", json=order, headers=H).json()
    assert done["ok"] and re.fullmatch(r"HLA-\d{5}", done["ref"])
    found = client.post("/api/lookup", json={"orderNo": done["ref"], "postcode": "zz999zz"}, headers=H).json()
    assert found["order"]["ref"] == done["ref"]
    miss = client.post("/api/lookup", json={"orderNo": done["ref"], "postcode": "SS1 1AA"}, headers=H)
    assert miss.status_code == 404 and miss.json()["reason"] == "not_found"


def test_shp_api_001_refusals_are_400(client):
    response = client.post("/api/price", json={"lines": []}, headers=H)
    assert response.status_code == 400 and response.json()["reason"] == "bad_lines"
    assert client.post("/api/search", content="nope", headers={**H, "Content-Type": "application/json"}).status_code == 400
    assert client.post("/api/order", json={"lines": LINES}).status_code == 403              # PLT-SEC-013 Origin guard


def test_arc_hitl_002_hold_through_tools_then_confirm_on_page(client):
    priced = Price().invoke_sync({"lines": LINES, "giftWrap": None}, {})
    assert re.fullmatch(r"Q\d{6}", priced["basketId"])
    slot = Slots().invoke_sync({}, {})["slots"][0]
    held = Hold().invoke_sync({"basketId": priced["basketId"], "slotId": slot["slotId"],
                               "expectedTotalP": priced["totalP"], "lines": None}, {})
    assert held["ok"] and held["confirmUrl"] == f"{ORIGIN}/confirm?hold={held['holdId']}"
    status = client.get(f"/api/holds/{held['holdId']}").json()
    assert (status["status"], status["priceLabel"], status["kind"]) == ("held", "£23.40", "order")
    assert client.post(f"/api/holds/{held['holdId']}/confirm", json={**DETAILS, "postcode": "nope"},
                       headers=H).json()["reason"] == "bad_postcode"
    done = client.post(f"/api/holds/{held['holdId']}/confirm", json=DETAILS, headers=H).json()
    assert done["ok"]
    again = client.post(f"/api/holds/{held['holdId']}/decline", json={}, headers=H)
    assert again.status_code == 400 and again.json()["reason"] == "hold_used"
    assert client.get("/api/holds/" + "0" * 32).status_code == 404
    status = client.get(f"/api/holds/{held['holdId']}").json()
    assert status["ref"] == done["ref"]
    assert not any(secret in str(status) for secret in ("Zed", "Fictional Row", "ZZ99", "07700", "Secret"))


def test_shp_act_tools_refuse_and_never_order():
    assert Search().invoke_sync({"terms": None}, {})["reason"] == "bad_terms"
    assert Info().invoke_sync({}, {})["name"] == "Harrowmere Larder"
    assert not any(hasattr(base, name) for name in ("PlaceOrder", "ConfirmHold"))     # ARC-HITL: holds only
    result = Hold().invoke_sync({"lines": LINES, "slotId": "2026-01-01.1600", "expectedTotalP": 1}, {})
    assert result["reason"] == "slot_past"


class Broken(base.SearchProducts):
    site_id = "nowhere"


def test_plt_act_002_tool_errors_are_contained():
    assert Broken().invoke_sync({"terms": ["x"]}, {}) == {"ok": False, "reason": "internal_error"}
