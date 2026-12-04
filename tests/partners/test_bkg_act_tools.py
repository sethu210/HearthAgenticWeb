"""BKG-ACT-001/002/005, ARC-PARTNER-002, PLT-ACT-002: the booking coded tools, no LLM.

Tools and REST share one engine, so the same args on the same day give the same slots.
"""

import asyncio
import json
from datetime import date, timedelta

from fastapi.testclient import TestClient

from partners.booking import engine
from partners.booking.coded_tools import booking_tools as base
from partners.gateway import create_app

ORIGIN = "http://127.0.0.1:8101"
DETAILS = {"name": "Zed Quillfeather", "email": "zq@mail.example", "phone": "07700 900123", "notes": "Secret note"}


class Info(base.GetBusinessInfo):
    site_id = "dental"


class Find(base.FindSlots):
    site_id = "dental"


class Hold(base.HoldSlot):
    site_id = "dental"


def window() -> dict:
    start = date.today() + timedelta(days=3)
    return {"serviceId": "check_up", "category": "adult", "fromDate": start.isoformat(),
            "toDate": (start + timedelta(days=6)).isoformat(), "max": 20}


def test_bkg_act_002_rest_and_tool_parity():
    rest = TestClient(create_app("dental"), base_url=ORIGIN).post("/api/slots", json=window(),
                                                                 headers={"Origin": ORIGIN}).json()
    tool = Find().invoke_sync(window(), {})
    assert rest == tool and tool["slots"]


def test_bkg_act_005_hold_through_tool_then_status():
    slot = Find().invoke_sync(window(), {})["slots"][0]
    held = Hold().invoke_sync({"slotId": slot["slotId"], "serviceId": "check_up", "category": "adult",
                               "expectedPriceP": slot["priceP"]}, {})
    assert held["ok"] and held["confirmUrl"].startswith(ORIGIN + "/confirm?hold=")
    again = Hold().invoke_sync({"slotId": slot["slotId"], "serviceId": "check_up", "category": "adult",
                                "expectedPriceP": slot["priceP"]}, {})
    assert again["reason"] == "slot_unavailable"


def test_bkg_act_005_hold_ignores_personal_fields():
    slot = Find().invoke_sync(window(), {})["slots"][0]
    held = Hold().invoke_sync({"slotId": slot["slotId"], "serviceId": "check_up", "category": "adult",
                               "expectedPriceP": slot["priceP"], **DETAILS}, {})
    assert held["ok"]
    from partners.booking.store import BookingStore
    with BookingStore.for_site("dental").tx(engine._clock(None)) as tx:
        row = tx.hold(held["holdId"])
    assert not any(value in json.dumps(row) for value in DETAILS.values())


def test_bkg_act_no_tool_result_contains_typed_details():
    client = TestClient(create_app("dental"), base_url=ORIGIN)
    slots = Find().invoke_sync(window(), {})["slots"]
    client.post("/api/book", headers={"Origin": ORIGIN}, json={
        "slotId": slots[0]["slotId"], "serviceId": "check_up", "category": "adult",
        "expectedPriceP": slots[0]["priceP"], **DETAILS})
    outputs = [Info().invoke_sync({}, {}), Find().invoke_sync(window(), {}),
               Hold().invoke_sync({"slotId": slots[0]["slotId"], "serviceId": "check_up", "category": "adult",
                                   "expectedPriceP": slots[0]["priceP"]}, {})]
    text = json.dumps(outputs)
    assert not any(value in text for value in DETAILS.values())


def test_plt_act_002_internal_error(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("disk on fire")
    monkeypatch.setattr(engine, "find_slots", boom)
    assert Find().invoke_sync(window(), {}) == {"ok": False, "reason": "internal_error"}


def test_bkg_act_async_invoke_returns_json_text():
    text = asyncio.run(Info().async_invoke({}, {}))
    assert json.loads(text)["name"] == "Harrowmere Family Dental" and "£29.50" in text   # not £
