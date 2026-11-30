"""BKG-DATA-002/003, BKG-OPS-001..003, BKG-TEST-001: the booking engine, no LLM, no server.

NOW is Mon 30 Nov 2026 08:00 London. Dental hours: Mon-Wed, Fri 08:30-17:30, Thu to 19:00,
Sat 09:00-12:00; closed 25, 26, 28 Dec; 28-day window (to Mon 28 Dec); 2 hours' notice.
"""

import re
from datetime import timedelta

import pytest

from partners.booking import engine
from partners.booking.site import load_site
from tests.partners.conftest import NOW, REAL_SITES


def find(site, store, now=NOW, **args):
    return engine.find_slots(site, store, args, now)


def check(site, store, now=NOW, **args):
    return engine.check_booking(site, store, args, now)


def details(**over):
    return {"name": "Robin Ashdown", "email": "robin@mail.example", "phone": "", "notes": "", **over}


def book(site, store, slot, category, now=NOW, **over):
    return engine.book(site, store, {"slotId": slot["slotId"], "serviceId": slot["serviceId"],
                                     "category": category, "expectedPriceP": slot["priceP"],
                                     **details(**over)}, now)


# --- appointment edges (dental) -----------------------------------------------------------

def test_bkg_data_003_opening_and_closing_edges(dental, store):
    slots = find(dental, store, serviceId="check_up", category="child", fromDate="2026-12-07",
                 toDate="2026-12-07", max=20, earliest="08:00")["slots"]
    assert (slots[0]["start"], slots[0]["resourceId"]) == ("08:30", "dr_patel")
    assert slots[1]["start"] == "08:30" and slots[1]["resourceId"] == "dr_hughes"
    late = find(dental, store, serviceId="check_up", category="child", fromDate="2026-12-07",
                toDate="2026-12-07", earliest="17:00", max=20)["slots"]
    assert [(s["start"], s["end"]) for s in late] == [("17:10", "17:30")] * 2        # ends exactly at close


def test_bkg_data_003_thursday_late_and_saturday(dental, store):
    thu = find(dental, store, serviceId="check_up", category="adult", fromDate="2026-12-03",
               toDate="2026-12-03", earliest="18:00", max=20)["slots"]
    assert sorted({s["start"] for s in thu}) == ["18:10", "18:30"]                 # 18:50 would end 19:10
    sat = find(dental, store, serviceId="hygienist_clean", category="adult", fromDate="2026-12-05",
               toDate="2026-12-05", max=20)["slots"]
    assert [s["start"] for s in sat] == ["09:00", "09:30", "10:00", "10:30", "11:00", "11:30"]
    assert find(dental, store, serviceId="check_up", category="adult", fromDate="2026-12-06",
                toDate="2026-12-06")["slots"] == []                                # Sunday: no hours


def test_bkg_ops_002_notice_hours(dental, store):
    today = find(dental, store, serviceId="check_up", category="child", fromDate="2026-11-30",
                 toDate="2026-11-30")["slots"]
    assert today[0]["start"] == "10:10"                                            # >= 2 hours after 08:00
    slot = {"slotId": "check_up.2026-11-30.1010.dr_patel", "serviceId": "check_up", "category": "child"}
    assert check(dental, store, NOW + timedelta(minutes=10), **slot)["ok"]          # exactly 2 hours
    refused = check(dental, store, NOW + timedelta(minutes=11), **slot)
    assert refused["reason"] == "too_little_notice"


def test_bkg_ops_002_closed_date_and_window(dental, store):
    assert check(dental, store, slotId="check_up.2026-12-25.0830.dr_patel", serviceId="check_up",
                 category="child")["reason"] == "closed_date"
    assert check(dental, store, slotId="check_up.2026-12-29.0830.dr_patel", serviceId="check_up",
                 category="child")["reason"] == "date_out_of_range"
    assert check(dental, store, slotId="check_up.2026-11-27.0830.dr_patel", serviceId="check_up",
                 category="child")["reason"] == "date_out_of_range"                 # the past
    result = find(dental, store, serviceId="check_up", category="adult", fromDate="2026-12-20",
                  toDate="2027-01-05", earliest="17:00", max=20)
    assert result["toIso"] == "2026-12-28"                                         # clamped to the window
    assert {s["dateIso"] for s in result["slots"]} <= {"2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"}
    assert find(dental, store, serviceId="check_up", category="adult", fromDate="2026-11-01",
                toDate="2026-11-20")["reason"] == "date_out_of_range"


def test_bkg_ops_002_unknown_service_and_category(dental, store):
    assert find(dental, store, serviceId="braces", category="child", fromDate="2026-12-01",
                toDate="2026-12-02")["reason"] == "unknown_service"
    assert find(dental, store, serviceId="hygienist_clean", category="child", fromDate="2026-12-01",
                toDate="2026-12-02")["reason"] == "category_not_allowed"
    assert check(dental, store, slotId="hygienist_clean.2026-12-07.0830.jess_moore",
                 serviceId="hygienist_clean", category="child")["reason"] == "category_not_allowed"


@pytest.mark.parametrize("args, reason, field", [
    ({"fromDate": "1 Dec"}, "bad_date", "fromDate"),
    ({"toDate": "2026-02-30"}, "bad_date", "toDate"),
    ({"toDate": "2026-11-30"}, "bad_range", "toDate"),
    ({"toDate": "2026-12-29"}, "range_too_long", "toDate"),        # 29 days
    ({"earliest": "3:30pm"}, "bad_time", "earliest"),
    ({"max": 0}, "bad_max", "max"),
    ({"max": 21}, "bad_max", "max"),
])
def test_bkg_act_002_bad_search_args(dental, store, args, reason, field):
    base = {"serviceId": "check_up", "category": "child", "fromDate": "2026-12-01", "toDate": "2026-12-02"}
    result = find(dental, store, **{**base, **args})
    assert (result["ok"], result["reason"], result["field"]) == (False, reason, field)


def test_bkg_act_002_28_day_range_allowed_and_filters(dental, store):
    assert find(dental, store, serviceId="check_up", category="child", fromDate="2026-12-01",
                toDate="2026-12-28")["ok"]
    result = find(dental, store, serviceId="check_up", category="child", fromDate="2026-12-07",
                  toDate="2026-12-07", earliest="15:30", latest="16:10", max=3)
    assert [(s["start"], s["resourceId"]) for s in result["slots"]] == [
        ("15:30", "dr_patel"), ("15:30", "dr_hughes"), ("15:50", "dr_patel")]
    assert result["more"] is True
    everything = find(dental, store, serviceId="check_up", category="child", fromDate="2026-12-07",
                      toDate="2026-12-07", earliest="15:30", latest="16:10", max=20)
    assert {s["start"] for s in everything["slots"]} == {"15:30", "15:50", "16:10"} and not everything["more"]


def test_bkg_act_002_null_optional_args_mean_not_given(dental, store):
    """neuro-san passes omitted optional parameters as null (seen live, T-304)."""
    result = find(dental, store, serviceId="check_up", category="child", fromDate="2026-12-07",
                  toDate="2026-12-07", earliest=None, latest=None, max=None, age=None, nights=None)
    assert result["ok"] and len(result["slots"]) == 10
    slot = result["slots"][0]
    assert engine.hold(dental, store, {"slotId": slot["slotId"], "serviceId": "check_up", "category": "child",
                                       "expectedPriceP": 0, "age": None}, NOW)["ok"]


def test_bkg_test_001_price_per_category(dental, store):
    for service, category, price, label in [("check_up", "child", 0, "£0.00"), ("check_up", "adult", 2950, "£29.50"),
                                            ("emergency", "child", 2500, "£25.00"),
                                            ("hygienist_clean", "adult", 5500, "£55.00")]:
        slot = find(dental, store, serviceId=service, category=category, fromDate="2026-12-07",
                    toDate="2026-12-07")["slots"][0]
        assert (slot["priceP"], slot["priceLabel"]) == (price, label)


def test_bkg_data_003_overlapping_services_share_a_resource(dental, store):
    clean = find(dental, store, serviceId="hygienist_clean", category="adult", fromDate="2026-12-07",
                 toDate="2026-12-07")["slots"][0]                                      # 08:30-09:00 Jess
    assert engine.hold(dental, store, {**{k: clean[k] for k in ("slotId", "serviceId")}, "category": "adult",
                                       "expectedPriceP": clean["priceP"]}, NOW)["ok"]
    fluoride = find(dental, store, serviceId="fluoride_varnish", category="child", fromDate="2026-12-07",
                    toDate="2026-12-07")["slots"]
    assert fluoride[0]["start"] == "09:00"                                             # 08:30-08:50 blocked


# --- determinism (BKG-DATA-002) -------------------------------------------------------------

@pytest.mark.parametrize("site_id", REAL_SITES)
def test_bkg_data_002_seeded_busy_slots_are_deterministic(site_id, store):
    site = load_site(site_id)
    service = site["services"][0]
    args = {"serviceId": service["id"], "category": service["categories"][0], "fromDate": "2026-12-01",
            "toDate": "2026-12-14", "max": 20}
    first = engine.find_slots(site, store, args, NOW)
    assert first == engine.find_slots(site, store, args, NOW)
    free = engine.find_slots({**site, "seedBusyRate": 0}, store, args, NOW)
    assert first["ok"] and first["slots"], "the seed must leave some free times"
    assert first["slots"] != free["slots"], "the seed must make some times busy"


@pytest.mark.parametrize("site_id", REAL_SITES)
def test_bkg_test_001_every_service_and_category_has_slots(site_id, store):
    site = load_site(site_id)
    for service in site["services"]:
        for category in service["categories"]:
            result = engine.find_slots(site, store, {"serviceId": service["id"], "category": category,
                                                     "fromDate": "2026-12-01", "toDate": "2026-12-14"}, NOW)
            assert result["ok"] and result["slots"], (service["id"], category)
            assert all(s["priceP"] == service["pricesP"][category] for s in result["slots"] if "nights" not in s)


# --- session kind ------------------------------------------------------------------------------

def hold_args(slot, category, **extra):
    return {"slotId": slot["slotId"], "serviceId": slot["serviceId"], "category": category,
            "expectedPriceP": slot["priceP"], **extra}


def test_bkg_data_003_course_skips_closed_weeks(session_site, store):
    slots = find(session_site, store, serviceId="swim", category="child", fromDate="2026-12-01",
                 toDate="2026-12-27")["slots"]
    assert [s["dateIso"] for s in slots] == ["2026-12-19", "2026-12-26"]       # 5 and 12 Dec courses hit 12 Dec
    assert slots[0]["sessions"] == 3 and slots[0]["lastDateIso"] == "2027-01-02"
    assert slots[0]["placesLeft"] == 2


def test_bkg_ops_002_session_capacity_one_then_zero(session_site, store):
    slot = find(session_site, store, serviceId="swim", category="child", fromDate="2026-12-19",
                toDate="2026-12-19")["slots"][0]
    assert engine.hold(session_site, store, hold_args(slot, "child", age=7), NOW)["ok"]
    after = find(session_site, store, serviceId="swim", category="child", fromDate="2026-12-19",
                 toDate="2026-12-19")["slots"]
    assert after[0]["placesLeft"] == 1                                         # 1 place left
    assert engine.hold(session_site, store, hold_args(slot, "child", age=8), NOW)["ok"]
    assert find(session_site, store, serviceId="swim", category="child", fromDate="2026-12-19",
                toDate="2026-12-19")["slots"] == []                            # 0 left: not offered
    assert engine.hold(session_site, store, hold_args(slot, "child", age=9), NOW)["reason"] == "no_places_left"


def test_bkg_ops_002_session_age_bounds(session_site, store):
    slot = find(session_site, store, serviceId="swim", category="child", fromDate="2026-12-19",
                toDate="2026-12-19")["slots"][0]
    assert engine.hold(session_site, store, hold_args(slot, "child"), NOW)["reason"] == "age_required"
    for age, ok in [(3, False), (4, True), (11, True), (12, False)]:
        result = check(session_site, store, **hold_args(slot, "child", age=age))
        assert result["ok"] is ok, age
        if not ok:
            assert result["reason"] == "age_out_of_range"
    assert find(session_site, store, serviceId="swim", category="child", fromDate="2026-12-19",
                toDate="2026-12-19", age=12)["reason"] == "age_out_of_range"
    assert check(session_site, store, **hold_args(slot, "child", age=30))["reason"] == "bad_age"


def test_bkg_ops_002_session_without_age_bounds_and_family_price(session_site, store):
    slot = find(session_site, store, serviceId="football", category="family", fromDate="2026-12-01",
                toDate="2026-12-07")["slots"][0]
    assert (slot["dateIso"], slot["priceP"], slot["placesLeft"]) == ("2026-12-02", 900, 1)
    assert engine.hold(session_site, store, hold_args(slot, "family"), NOW)["ok"]
    assert engine.hold(session_site, store, hold_args(slot, "family"), NOW)["reason"] == "no_places_left"


# --- stay kind ------------------------------------------------------------------------------------

def stay_slot(day, nights, unit="sea"):
    return {"slotId": f"cottage.{day}.{nights}n.{unit}", "serviceId": "cottage", "category": "family"}


def test_bkg_data_003_stay_changeover_and_nights(stay_site, store):
    result = find(stay_site, store, serviceId="cottage", category="family", fromDate="2026-12-01",
                  toDate="2026-12-08", max=20)
    assert {s["dateIso"] for s in result["slots"]} == {"2026-12-04", "2026-12-07"}   # Fri and Mon only
    assert all(s["nights"] == 2 for s in result["slots"])                            # default minNights
    assert check(stay_site, store, **stay_slot("2026-12-05", 2))["reason"] == "not_changeover_day"
    assert check(stay_site, store, **stay_slot("2026-12-04", 1))["reason"] == "nights_out_of_range"
    assert check(stay_site, store, **stay_slot("2026-12-04", 8))["reason"] == "nights_out_of_range"
    week = check(stay_site, store, **stay_slot("2026-12-04", 7))
    assert week["ok"] and week["priceP"] == 7 * 9000
    assert find(stay_site, store, serviceId="cottage", category="family", fromDate="2026-12-01",
                toDate="2026-12-08", nights=9)["reason"] == "nights_out_of_range"


def test_bkg_data_003_stay_nights_overlap(stay_site, store):
    fri = check(stay_site, store, **stay_slot("2026-12-04", 3))
    assert engine.hold(stay_site, store, {**stay_slot("2026-12-04", 3), "expectedPriceP": fri["priceP"]}, NOW)["ok"]
    assert check(stay_site, store, **stay_slot("2026-12-07", 2))["ok"]                 # Mon after: free
    assert check(stay_site, store, **stay_slot("2026-11-30", 5))["reason"] == "slot_unavailable"
    units = {s["unitId"] for s in find(stay_site, store, serviceId="cottage", category="family",
                                       fromDate="2026-12-04", toDate="2026-12-04")["slots"]}
    assert units == {"mill"}


# --- refusals for slots, details and price -------------------------------------------------------------

def test_bkg_ops_002_slot_unknown_or_taken(dental, store):
    base = {"serviceId": "check_up", "category": "child"}
    for bad in ["nonsense", "check_up.2026-12-07.0835.dr_patel", "check_up.2026-12-07.0830.jess_moore",
                "emergency.2026-12-07.0830.dr_patel", "check_up.2026-12-07.2500.dr_patel", 7, None, "x" * 81]:
        assert check(dental, store, slotId=bad, **base)["reason"] == "slot_unavailable", bad
    slot = find(dental, store, fromDate="2026-12-07", toDate="2026-12-07", **base)["slots"][0]
    assert book(dental, store, slot, "child")["ok"]
    assert check(dental, store, slotId=slot["slotId"], **base)["reason"] == "slot_unavailable"
    assert slot["slotId"] not in {s["slotId"] for s in find(dental, store, fromDate="2026-12-07",
                                                            toDate="2026-12-07", **base)["slots"]}


@pytest.mark.parametrize("over, reason", [
    ({"name": ""}, "bad_name"), ({"name": "x" * 61}, "bad_name"), ({"name": None}, "bad_name"),
    ({"email": "robin"}, "bad_email"), ({"email": "robin@mail"}, "bad_email"), ({"email": ""}, "bad_email"),
    ({"phone": "12345"}, "bad_phone"), ({"phone": "0" * 14}, "bad_phone"), ({"phone": "0770 090 012a"}, "bad_phone"),
    ({"notes": "n" * 201}, "notes_too_long"),
])
def test_bkg_ops_002_details(dental, store, over, reason):
    slot = find(dental, store, serviceId="check_up", category="child", fromDate="2026-12-07",
                toDate="2026-12-07")["slots"][0]
    result = book(dental, store, slot, "child", **over)
    assert (result["ok"], result["reason"]) == (False, reason)


def test_bkg_ops_002_details_edges_accepted(dental, store):
    slots = find(dental, store, serviceId="check_up", category="child", fromDate="2026-12-07",
                 toDate="2026-12-07")["slots"]
    assert book(dental, store, slots[0], "child", name="x" * 60, phone="+44 7700 900123", notes="n" * 200)["ok"]
    assert book(dental, store, slots[1], "child", phone="(01632) 960101")["ok"]


def test_plt_act_006_price_mismatch(dental, store):
    slot = find(dental, store, serviceId="check_up", category="adult", fromDate="2026-12-07",
                toDate="2026-12-07")["slots"][0]
    result = engine.hold(dental, store, {**hold_args(slot, "adult"), "expectedPriceP": 2000}, NOW)
    assert (result["reason"], result["priceP"], result["priceLabel"]) == ("price_changed", 2950, "£29.50")
    assert engine.hold(dental, store, {"slotId": slot["slotId"], "serviceId": "check_up", "category": "adult"},
                       NOW)["reason"] == "bad_price"
    assert engine.hold(dental, store, {**hold_args(slot, "adult"), "expectedPriceP": "2950"},
                       NOW)["reason"] == "bad_price"


# --- references, find my booking, cancel (BKG-OPS-003) -----------------------------------------------

def test_bkg_ops_003_reference_format_and_unique(dental, store, monkeypatch):
    draws = iter([1234, 1234, 4321])
    monkeypatch.setattr(engine.secrets, "randbelow", lambda n: next(draws))
    slots = find(dental, store, serviceId="check_up", category="child", fromDate="2026-12-07",
                 toDate="2026-12-07")["slots"]
    first, second = book(dental, store, slots[0], "child"), book(dental, store, slots[1], "child")
    assert first["ref"] == "HFD-2234" and second["ref"] == "HFD-5321"
    assert re.fullmatch(r"HFD-\d{4}", first["ref"])


def test_bkg_ops_001_lookup_and_cancel(dental, store):
    slot = find(dental, store, serviceId="check_up", category="child", fromDate="2026-12-07",
                toDate="2026-12-07")["slots"][0]
    ref = book(dental, store, slot, "child", name="Robin  de Ashdown")["ref"]
    found = engine.lookup(store, ref.lower(), "ASHDOWN")
    assert found["ok"] and found["booking"]["status"] == "booked" and found["booking"]["dateIso"] == "2026-12-07"
    assert "Robin" not in str(found)
    assert engine.lookup(store, ref, "Smith") == {"ok": False, "reason": "not_found"}
    assert engine.lookup(store, "HFD-0000", "Ashdown") == {"ok": False, "reason": "not_found"}
    assert engine.cancel(store, ref, "Smith")["reason"] == "not_found"
    assert engine.cancel(store, ref, "ashdown", NOW)["booking"]["status"] == "cancelled"
    assert engine.cancel(store, ref, "ashdown", NOW)["reason"] == "already_cancelled"
    assert check(dental, store, slotId=slot["slotId"], serviceId="check_up", category="child")["ok"]  # freed


def test_bkg_act_001_business_info(dental):
    info = engine.get_info(dental, NOW)
    assert info["todayIso"] == "2026-11-30" and info["todayLabel"] == "Mon 30 Nov 2026"
    assert [c["dateIso"] for c in info["closedDates"]] == ["2026-12-25", "2026-12-26", "2026-12-28"]
    check_up = next(s for s in info["services"] if s["id"] == "check_up")
    assert check_up["prices"] == [
        {"category": "child", "categoryLabel": "Child (under 18)", "priceP": 0, "priceLabel": "£0.00"},
        {"category": "adult", "categoryLabel": "Adult", "priceP": 2950, "priceLabel": "£29.50"}]
    assert check_up["with"] == ["Dr Priya Patel", "Dr Tom Hughes"]
    assert info["pageUrl"] == "http://127.0.0.1:8101/" and info["phone"] == "01632 960101"
    assert info["rules"]["holdMinutes"] == 10
