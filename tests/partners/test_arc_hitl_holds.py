"""ARC-HITL-001/003, BKG-OPS-004: holds expire, block their slot, and confirm or decline once."""

import re
from datetime import timedelta

from partners.booking import engine
from tests.partners.conftest import NOW

DETAILS = {"name": "Robin Ashdown", "email": "robin@mail.example", "phone": "07700 900123", "notes": "Nervous"}


def first_slot(site, store, now=NOW):
    return engine.find_slots(site, store, {"serviceId": "check_up", "category": "child", "fromDate": "2026-12-07",
                                           "toDate": "2026-12-07"}, now)["slots"][0]


def hold_first(site, store, now=NOW):
    slot = first_slot(site, store, now)
    result = engine.hold(site, store, {"slotId": slot["slotId"], "serviceId": "check_up", "category": "child",
                                       "expectedPriceP": slot["priceP"]}, now)
    return slot, result


def test_arc_hitl_001_hold_shape(dental, store):
    slot, held = hold_first(dental, store)
    assert held["ok"] and re.fullmatch(r"[0-9a-f]{32}", held["holdId"])
    assert held["confirmUrl"] == f"http://127.0.0.1:8101/confirm?hold={held['holdId']}"
    assert held["summary"] == "Check-up, Child (under 18): Mon 7 Dec 2026 08:30–08:50 with Dr Priya Patel"
    assert held["priceLabel"] == "£0.00"
    assert held["expiresAt"] == "2026-11-30T08:10:00+00:00"
    assert held["expiresLabel"] == "Held until 08:10 (10 minutes)"
    status = engine.hold_status(store, held["holdId"], NOW)
    assert status["status"] == "held" and status["secondsLeft"] == 600 and "ref" not in status


def test_bkg_ops_004_double_hold_refused_and_slot_hidden(dental, store):
    slot, held = hold_first(dental, store)
    again = engine.hold(dental, store, {"slotId": slot["slotId"], "serviceId": "check_up", "category": "child",
                                        "expectedPriceP": 0}, NOW + timedelta(minutes=5))
    assert again["reason"] == "slot_unavailable"
    assert first_slot(dental, store)["slotId"] != slot["slotId"]


def test_bkg_ops_004_expiry_is_lazy_and_exact(dental, store):
    slot, held = hold_first(dental, store)
    almost = NOW + timedelta(minutes=9, seconds=59)
    assert engine.hold_status(store, held["holdId"], almost)["status"] == "held"
    assert engine.hold_status(store, held["holdId"], almost)["secondsLeft"] == 1
    later = NOW + timedelta(minutes=10)
    assert first_slot(dental, store, later)["slotId"] == slot["slotId"]           # free again
    status = engine.hold_status(store, held["holdId"], later)
    assert status["status"] == "expired" and status["secondsLeft"] == 0
    assert engine.confirm_hold(dental, store, held["holdId"], DETAILS, later)["reason"] == "hold_expired"
    assert engine.decline_hold(store, held["holdId"], later)["reason"] == "hold_expired"
    _, new = hold_first(dental, store, later)                                     # someone else can hold it
    assert new["ok"] and new["holdId"] != held["holdId"]


def test_arc_hitl_002_confirm_books_once(dental, store):
    slot, held = hold_first(dental, store)
    assert engine.confirm_hold(dental, store, held["holdId"], {**DETAILS, "email": "nope"}, NOW)["reason"] == "bad_email"
    assert engine.hold_status(store, held["holdId"], NOW)["status"] == "held"      # a bad form changes nothing
    done = engine.confirm_hold(dental, store, held["holdId"], DETAILS, NOW + timedelta(minutes=9))
    assert done["ok"] and re.fullmatch(r"HFD-\d{4}", done["ref"]) and done["summary"] == held["summary"]
    status = engine.hold_status(store, held["holdId"], NOW + timedelta(minutes=30))
    assert (status["status"], status["ref"]) == ("confirmed", done["ref"])         # stays confirmed after 10 min
    assert first_slot(dental, store, NOW + timedelta(minutes=30))["slotId"] != slot["slotId"]  # booked
    assert engine.confirm_hold(dental, store, held["holdId"], DETAILS, NOW)["reason"] == "hold_used"
    assert engine.decline_hold(store, held["holdId"], NOW)["reason"] == "hold_used"
    assert engine.lookup(store, done["ref"], "Ashdown")["booking"]["status"] == "booked"


def test_arc_hitl_002_decline_releases(dental, store):
    slot, held = hold_first(dental, store)
    assert engine.decline_hold(store, held["holdId"], NOW)["status"] == "declined"
    assert engine.hold_status(store, held["holdId"], NOW)["status"] == "declined"
    assert first_slot(dental, store)["slotId"] == slot["slotId"]
    assert engine.confirm_hold(dental, store, held["holdId"], DETAILS, NOW)["reason"] == "hold_used"


def test_bkg_ops_004_unknown_hold_ids(dental, store):
    for bad in ["", "abc", "0" * 32, "G" * 32, None, 5, "../" * 11]:
        assert engine.hold_status(store, bad, NOW)["reason"] == "hold_unknown"
        assert engine.confirm_hold(dental, store, bad, DETAILS, NOW)["reason"] == "hold_unknown"
        assert engine.decline_hold(store, bad, NOW)["reason"] == "hold_unknown"


def test_arc_priv_003_hold_status_has_no_personal_data(dental, store):
    _, held = hold_first(dental, store)
    engine.confirm_hold(dental, store, held["holdId"], DETAILS, NOW)
    text = str(engine.hold_status(store, held["holdId"], NOW))
    for value in DETAILS.values():
        assert value not in text
