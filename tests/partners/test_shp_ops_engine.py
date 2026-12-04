"""SHP-OPS-001..003, SHP-ACT-002/003/008/009, ARC-HITL-001/003: the shop engine, no LLM.

A synthetic shop covers totals boundaries, variants, gift wrap and small capacities; the
Larder's own data covers search and delivery slots. NOW is Mon 30 Nov 2026 08:00 London.
"""

import copy
import re
from datetime import datetime, timedelta, timezone

import pytest

from partners.booking.site import with_registry
from partners.shop import engine
from partners.shop.site import load_shop_site, validate_shop
from partners.shop.store import ShopStore

NOW = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)
MON, TUE, WED = "2026-11-30.1600", "2026-12-01.1600", "2026-12-02.1600"
DETAILS = {"name": "Zed Quillfeather", "address": "1 Fictional Row", "postcode": "zz99 9zz",
           "phone": "07700 900123", "notes": "Secret note"}

SHOP = {
    "id": "shoptest", "name": "Shop Test", "tagline": "Test", "businessKind": "grocer",
    "address": "Fictional address, Harrowmere", "phone": "01632 960198", "email": "orders@test.example",
    "seedBusyRate": 0,
    "categories": [{"id": "food", "label": "Food"}, {"id": "kit", "label": "Kit"}],
    "products": [
        {"id": "big", "name": "Big hamper", "category": "food", "priceP": 3999, "unit": "each",
         "tags": ["vegetarian"], "allergens": ["milk"], "mayContain": [], "stock": 5, "variants": None},
        {"id": "penny", "name": "Penny sweet", "category": "food", "priceP": 1, "unit": "each",
         "tags": ["vegan", "vegetarian"], "allergens": [], "mayContain": ["peanuts"], "stock": 3, "variants": None},
        {"id": "sold", "name": "Sold out jam", "category": "food", "priceP": 200, "unit": "jar",
         "tags": ["vegan", "vegetarian"], "allergens": [], "mayContain": [], "stock": 0, "variants": None},
        {"id": "polo", "name": "School polo", "category": "kit", "priceP": 600, "unit": "each", "tags": [],
         "allergens": [], "mayContain": [], "stock": 0,
         "variants": [{"id": "age_7_8", "label": "Age 7–8", "stock": 2}, {"id": "age_9_10", "label": "Age 9–10", "stock": 0}]},
    ],
    "delivery": {"feeP": 350, "freeOverP": 4000, "minOrderP": 1500, "aheadDays": 3, "sameDayCutoff": "12:00",
                 "slots": [{"weekday": "Mon", "start": "16:00", "end": "18:00", "capacity": 1},
                           {"weekday": "Tue", "start": "16:00", "end": "18:00", "capacity": 2},
                           {"weekday": "Wed", "start": "16:00", "end": "18:00", "capacity": 2}]},
    "options": {"giftWrapP": 300},
    "policies": [{"title": "Test", "text": "Test policy."}],
    "rules": {"maxQtyPerLine": 4, "maxLines": 3},
    "cannotDo": ["anything else"], "sampleQueries": ["a?", "b?", "c?", "d?"],
}


@pytest.fixture
def shop():
    assert validate_shop(SHOP) == []
    return with_registry(copy.deepcopy(SHOP), "TST", "http://127.0.0.1:8198", front_agent="test_assistant")


@pytest.fixture
def larder():
    return load_shop_site("larder")


@pytest.fixture
def store(tmp_path):
    return ShopStore(tmp_path / "shop.db")


def price(site, store, lines, **extra):
    return engine.price_lines(site, store, {"lines": lines, **extra}, NOW)


def hold(site, store, lines, slot=TUE, total=None, now=NOW, **extra):
    if total is None:
        total = price(site, store, lines, **({"giftWrap": extra["giftWrap"]} if "giftWrap" in extra else {}))["totalP"]
    return engine.hold_basket(site, store, {"lines": lines, "slotId": slot, "expectedTotalP": total, **extra}, now)


BIG = [{"productId": "big", "qty": 1}]


# --- totals (SHP-OPS-003) --------------------------------------------------------------

def test_shp_ops_003_delivery_charged_below_free_over(shop, store):
    result = price(shop, store, BIG)                                       # freeOverP - 1
    assert (result["subtotalP"], result["deliveryP"], result["totalP"]) == (3999, 350, 4349)
    assert result["labels"] == {"subtotal": "£39.99", "delivery": "£3.50", "total": "£43.49", "toFreeDelivery": "£0.01"}


def test_shp_ops_003_delivery_free_at_free_over(shop, store):
    result = price(shop, store, BIG + [{"productId": "penny", "qty": 1}])  # exactly freeOverP
    assert (result["subtotalP"], result["deliveryP"], result["totalP"]) == (4000, 0, 4000)
    assert result["labels"]["delivery"] == "Free" and "toFreeDeliveryP" not in result


def test_shp_ops_003_gift_wrap_added(shop, store):
    result = price(shop, store, BIG, giftWrap=True)
    assert (result["giftWrapP"], result["totalP"]) == (300, 4649)


def test_shp_ops_003_same_product_twice_is_one_line(shop, store):
    result = price(shop, store, [{"productId": "penny", "qty": 1}, {"productId": "penny", "qty": 2}])
    assert [(l["productId"], l["qty"], l["lineP"]) for l in result["lines"]] == [("penny", 3, 3)]


def test_shp_ops_003_larder_totals_by_hand(larder, store):
    lines = [{"productId": "penne_500g", "qty": 2}, {"productId": "passata_500g", "qty": 1},
             {"productId": "mature_cheddar_400g", "qty": 1}]
    result = price(larder, store, lines)
    assert (result["subtotalP"], result["deliveryP"], result["totalP"]) == (560, 350, 910)
    assert result["belowMinimum"] and result["minOrderLabel"] == "£15.00"


# --- refusals (SHP-OPS-002) -------------------------------------------------------------

@pytest.mark.parametrize("line, reason", [
    ({"productId": "nope", "qty": 1}, "unknown_product"),
    ({"productId": "penny", "qty": 0}, "bad_qty"),
    ({"productId": "penny", "qty": True}, "bad_qty"),
    ({"productId": "penny", "qty": 5}, "qty_over_limit"),
    ({"productId": "penny", "qty": 4}, "not_enough_stock"),
    ({"productId": "sold", "qty": 1}, "out_of_stock"),
    ({"productId": "polo", "qty": 1}, "unknown_variant"),
    ({"productId": "polo", "variantId": "age_99", "qty": 1}, "unknown_variant"),
    ({"productId": "penny", "variantId": "age_7_8", "qty": 1}, "unknown_variant"),
    ({"productId": "polo", "variantId": "age_9_10", "qty": 1}, "out_of_stock"),
])
def test_shp_ops_002_line_refusals(shop, store, line, reason):
    result = price(shop, store, BIG + [line])
    assert result["ok"] and result["refusals"][0]["reason"] == reason and result["refusals"][0]["index"] == 1
    assert [l["productId"] for l in result["lines"]] == ["big"]              # the good line is still priced
    assert hold(shop, store, BIG + [line], total=4349)["reason"] == reason    # a hold refuses the basket


def test_shp_ops_002_variant_line(shop, store):
    result = price(shop, store, BIG + [{"productId": "polo", "variantId": "age_7_8", "qty": 2}])
    assert result["refusals"] == [] and result["lines"][1]["variantLabel"] == "Age 7–8"


@pytest.mark.parametrize("args, reason", [
    ({"lines": []}, "bad_lines"),
    ({"lines": "big"}, "bad_lines"),
    ({"lines": [{"productId": p, "qty": 1} for p in ("big", "penny", "sold", "polo")]}, "too_many_lines"),
    ({"lines": BIG, "giftWrap": "yes"}, "bad_gift_wrap"),
])
def test_shp_ops_002_basket_refusals(shop, store, args, reason):
    assert engine.price_lines(shop, store, args, NOW)["reason"] == reason


def test_shp_ops_002_gift_wrap_not_offered(larder, store):
    assert price(larder, store, [{"productId": "olive_oil_500ml", "qty": 4}], giftWrap=True)["reason"] == \
        "gift_wrap_not_offered"


def test_shp_ops_002_below_minimum(shop, store):
    result = hold(shop, store, [{"productId": "penny", "qty": 1}])
    assert (result["reason"], result["minOrderLabel"]) == ("below_minimum", "£15.00")


@pytest.mark.parametrize("slot, now, reason", [
    ("2026-12-01.1700", NOW, "slot_unknown"),                     # no slot starts then
    ("2026-12-05.1600", NOW, "slot_out_of_range"),                # beyond aheadDays (3: Mon-Wed)
    ("2026-11-29.1600", NOW, "slot_past"),
    ("tomorrow", NOW, "slot_unknown"),
    (MON, NOW.replace(hour=12), "same_day_closed"),               # same day after the 12:00 cutoff
    (MON, NOW.replace(hour=16, minute=30), "slot_past"),
])
def test_shp_ops_002_slot_refusals(shop, store, slot, now, reason):
    assert hold(shop, store, BIG, slot=slot, total=4349, now=now)["reason"] == reason


def test_shp_ops_002_slot_full(shop, store):
    assert hold(shop, store, BIG, slot=MON)["ok"]                 # Monday's capacity is 1
    assert hold(shop, store, BIG, slot=MON)["reason"] == "slot_full"
    assert MON not in [s["slotId"] for s in engine.delivery_slots(shop, store, {}, NOW)["slots"]]


def test_shp_ops_002_expected_total(shop, store):
    assert hold(shop, store, BIG, total=4000) == {"ok": False, "reason": "total_changed", "field": "expectedTotalP",
                                                  "totalP": 4349, "totalLabel": "£43.49"}
    assert engine.hold_basket(shop, store, {"lines": BIG, "slotId": TUE}, NOW)["reason"] == "bad_total"
    assert hold(shop, store, BIG, total="4349")["reason"] == "bad_total"


# --- holds (ARC-HITL-001/003) ------------------------------------------------------------

def test_arc_hitl_001_hold_reserves_stock_until_expiry(shop, store):
    lines = BIG + [{"productId": "penny", "qty": 3}]
    held = hold(shop, store, lines)
    assert held["ok"] and re.fullmatch(r"[0-9a-f]{32}", held["holdId"])
    assert held["confirmUrl"] == f"http://127.0.0.1:8198/confirm?hold={held['holdId']}"
    assert held["summary"] == "Groceries, 4 items (2 products): delivery Tue 1 Dec 2026 16:00–18:00"
    assert held["totalLabel"] == held["priceLabel"] == "£40.02"
    assert price(shop, store, [{"productId": "penny", "qty": 1}])["refusals"][0]["reason"] == "out_of_stock"
    later = NOW + timedelta(minutes=10)
    assert engine.price_lines(shop, store, {"lines": [{"productId": "penny", "qty": 1}]}, later)["refusals"] == []
    assert engine.hold_status(store, held["holdId"], later)["status"] == "expired"
    assert engine.confirm_hold(shop, store, held["holdId"], DETAILS, later)["reason"] == "hold_expired"


def test_arc_hitl_002_confirm_places_order_once(shop, store):
    held = hold(shop, store, BIG)
    done = engine.confirm_hold(shop, store, held["holdId"], DETAILS, NOW + timedelta(minutes=5))
    assert done["ok"] and re.fullmatch(r"TST-\d{5}", done["ref"])                # SHP-OPS-003
    assert engine.confirm_hold(shop, store, held["holdId"], DETAILS, NOW)["reason"] == "hold_used"
    status = engine.hold_status(store, held["holdId"], NOW + timedelta(hours=1))
    assert (status["status"], status["ref"], status["kind"]) == ("confirmed", done["ref"], "order")
    # The order keeps the stock: 4 of 5 hampers left.
    assert engine.search(shop, store, {}, NOW)["products"][0]["available"] == 4


def test_arc_hitl_003_status_has_no_personal_data(shop, store):
    held = hold(shop, store, BIG)
    engine.confirm_hold(shop, store, held["holdId"], DETAILS, NOW)
    text = str(engine.hold_status(store, held["holdId"], NOW))
    for secret in ("Zed", "Quillfeather", "Fictional Row", "ZZ99", "07700", "Secret"):
        assert secret not in text
    status = engine.hold_status(store, held["holdId"], NOW)
    assert status["lines"][0]["allergens"] == ["milk"] and status["dateIso"] == "2026-12-01"
    assert status["labels"]["total"] == status["priceLabel"] == "£43.49"


def test_arc_hitl_003_decline_releases(shop, store):
    held = hold(shop, store, BIG, slot=MON)
    assert engine.decline_hold(store, held["holdId"], NOW)["status"] == "declined"
    assert engine.decline_hold(store, held["holdId"], NOW)["reason"] == "hold_used"
    assert hold(shop, store, BIG, slot=MON)["ok"]                               # the slot is free again


@pytest.mark.parametrize("hold_id", ["0" * 32, "nope", None])
def test_arc_hitl_003_unknown_hold(shop, store, hold_id):
    assert engine.hold_status(store, hold_id, NOW)["reason"] == "hold_unknown"
    assert engine.confirm_hold(shop, store, hold_id, DETAILS, NOW)["reason"] == "hold_unknown"
    assert engine.decline_hold(store, hold_id, NOW)["reason"] == "hold_unknown"


# --- basketId (T-500) ----------------------------------------------------------------------

def test_t500_quote_then_hold_by_basket_id(shop, store):
    quoted = engine.price_lines(shop, store, {"lines": BIG, "giftWrap": True}, NOW, quote=True)
    assert re.fullmatch(r"Q\d{6}", quoted["basketId"])
    held = engine.hold_basket(shop, store, {"basketId": quoted["basketId"], "slotId": TUE,
                                            "expectedTotalP": quoted["totalP"]}, NOW)
    assert held["ok"] and held["totalP"] == 4649                                # gift wrap kept from the quote
    assert "basketId" not in price(shop, store, BIG)                            # the page's pricing makes no quote


def test_t500_no_quote_for_refused_or_small_baskets(shop, store):
    assert "basketId" not in engine.price_lines(shop, store, {"lines": BIG + [{"productId": "sold", "qty": 1}]},
                                                NOW, quote=True)
    assert "basketId" not in engine.price_lines(shop, store, {"lines": [{"productId": "penny", "qty": 1}]},
                                                NOW, quote=True)


def test_t500_unknown_or_expired_basket(shop, store):
    quoted = engine.price_lines(shop, store, {"lines": BIG}, NOW, quote=True)
    late = NOW + timedelta(minutes=61)
    for basket_id, now in (("Q000000", NOW), ("nope", NOW), (quoted["basketId"], late)):
        result = engine.hold_basket(shop, store, {"basketId": basket_id, "slotId": TUE, "expectedTotalP": 4349}, now)
        assert result["reason"] == "basket_unknown"


# --- checkout and find my order ------------------------------------------------------------

@pytest.mark.parametrize("field, value, reason", [
    ("name", "", "bad_name"), ("name", "x" * 61, "bad_name"),
    ("address", "", "bad_address"), ("address", "x" * 101, "bad_address"),
    ("postcode", "12345", "bad_postcode"), ("postcode", None, "bad_postcode"),
    ("phone", "123", "bad_phone"), ("notes", "x" * 201, "notes_too_long"),
])
def test_shp_ops_002_details(shop, store, field, value, reason):
    held = hold(shop, store, BIG)
    assert engine.confirm_hold(shop, store, held["holdId"], {**DETAILS, field: value}, NOW)["reason"] == reason
    order = {"lines": BIG, "slotId": WED, "expectedTotalP": 4349, **DETAILS, field: value}
    assert engine.place_order(shop, store, order, NOW)["reason"] == reason


def test_shp_ops_001_place_order_and_lookup(shop, store):
    done = engine.place_order(shop, store, {"lines": BIG, "slotId": WED, "expectedTotalP": 4349, **DETAILS}, NOW)
    assert done["ok"] and done["totalLabel"] == "£43.49"
    found = engine.lookup(store, done["ref"].lower(), "ZZ999ZZ", NOW)            # postcode normalised
    assert found["ok"] and found["order"]["lines"][0]["name"] == "Big hamper"
    assert "Zed" not in str(found)
    assert engine.lookup(store, done["ref"], "ZZ99 9ZY", NOW) == engine.lookup(store, "TST-00000", "ZZ99 9ZZ", NOW) \
        == {"ok": False, "reason": "not_found"}


# --- search and delivery slots on the Larder's data ----------------------------------------

def test_shp_act_002_best_match_per_term(larder, store):
    result = engine.search(larder, store, {"terms": ["penne", "passata", "cheese", "peppers", "caviar"]}, NOW)
    assert [r["productId"] for r in result["results"]] == ["penne_500g", "passata_500g", "mozzarella_125g",
                                                           "mixed_peppers_3"]
    assert result["unmatched"] == ["caviar"]
    assert result["results"][2]["allergens"] == ["milk"] and result["results"][0]["priceLabel"] == "£0.70"


def test_shp_act_002_free_from_gives_substitute(larder, store):
    result = engine.search(larder, store, {"terms": ["granola", "cheese", "pasta"], "freeFrom": ["peanuts", "milk"]},
                           NOW)
    assert result["unmatched"] == ["granola"]                                    # may contain peanuts
    assert result["filteredOut"][0] == {"term": "granola", "productId": "granola_500g",
                                        "name": "Fruit and seed granola 500g", "allergens": ["gluten"],
                                        "mayContain": ["peanuts", "tree_nuts"], "because": ["peanuts"]}
    assert result["results"][0]["productId"] == "dairy_free_cheese_200g"         # the substitute
    assert {f["term"] for f in result["filteredOut"]} == {"granola", "cheese"}


def test_shp_act_002_tags(larder, store):
    result = engine.search(larder, store, {"terms": ["pasta"], "tags": ["gluten_free"]}, NOW)
    assert result["results"][0]["productId"] == "gluten_free_fusilli_500g"


def test_shp_page_001_catalogue_filters(larder, store):
    everything = engine.search(larder, store, {}, NOW)
    assert everything["count"] == len(larder["products"]) and not everything["more"]
    pasta = engine.search(larder, store, {"query": "pasta"}, NOW)["products"]
    assert {"penne_500g", "gluten_free_fusilli_500g"} <= {p["productId"] for p in pasta}
    frozen = engine.search(larder, store, {"category": "frozen", "freeFrom": ["gluten"]}, NOW)["products"]
    assert frozen and all(p["category"] == "frozen" and "gluten" not in p["allergens"] for p in frozen)
    assert engine.search(larder, store, {"max": 5}, NOW)["more"]


@pytest.mark.parametrize("args, reason", [
    ({"terms": "penne"}, "bad_terms"), ({"terms": ["x" * 41]}, "bad_terms"), ({"terms": ["a"] * 13}, "bad_terms"),
    ({"category": "toys"}, "unknown_category"), ({"tags": ["keto"]}, "bad_tags"),
    ({"freeFrom": ["nuts"]}, "unknown_allergen"), ({"max": 0}, "bad_max"), ({"query": "x" * 41}, "bad_terms"),
])
def test_shp_act_002_refusals(larder, store, args, reason):
    assert engine.search(larder, store, args, NOW)["reason"] == reason


def test_shp_act_003_delivery_slots(larder, store):
    result = engine.delivery_slots(larder, store, {}, NOW)
    dates = {s["dateIso"] for s in result["slots"]}
    assert (result["todayIso"], result["lastIso"]) == ("2026-11-30", "2026-12-06")
    assert "2026-11-30" in dates and "2026-12-06" not in dates                   # today before noon; no Sundays
    assert all(re.fullmatch(r"\d{4}-\d{2}-\d{2}\.\d{4}", s["slotId"]) and 1 <= s["available"] <= 6
               for s in result["slots"])
    afternoon = engine.delivery_slots(larder, store, {}, NOW.replace(hour=12))
    assert "2026-11-30" not in {s["dateIso"] for s in afternoon["slots"]}         # same-day cutoff
    assert engine.delivery_slots(larder, store, {"fromDate": "2026-12-04"}, NOW)["slots"][0]["dateIso"] == "2026-12-04"
    assert engine.delivery_slots(larder, store, {"fromDate": "2026-12-25"}, NOW)["reason"] == "slot_out_of_range"
    assert engine.delivery_slots(larder, store, {"fromDate": "soon"}, NOW)["reason"] == "bad_date"
    assert engine.delivery_slots(larder, store, {}, NOW) == result                # seeded, so stable


def test_shp_act_001_info(larder):
    info = engine.get_info(larder, NOW)
    assert info["delivery"]["feeLabel"] == "£3.50" and info["delivery"]["freeOverLabel"] == "£40.00"
    assert info["giftWrap"] is None and len(info["allergens"]) == 14
    assert info["pageUrl"] == "http://127.0.0.1:8102/"


def test_shp_act_008_holdable_quote_carries_delivery_slots(shop, store):
    quoted = engine.price_lines(shop, store, {"lines": BIG}, NOW, quote=True)
    slots = engine.delivery_slots(shop, store, {}, NOW)["slots"]
    assert [s["slotId"] for s in quoted["deliverySlots"]] == [s["slotId"] for s in slots[:engine.QUOTE_SLOTS]]
    assert set(quoted["deliverySlots"][0]) <= {"slotId", "dateLabel", "start", "end"}
    small = engine.price_lines(shop, store, {"lines": [{"productId": "penny", "qty": 1}]}, NOW, quote=True)
    assert "deliverySlots" not in small                                          # not holdable: no slots
