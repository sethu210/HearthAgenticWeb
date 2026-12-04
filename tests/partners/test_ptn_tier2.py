"""PTN-3/4/5, T-701..T-703: Leisure's holiday club, Outfitters' sizes and gift wrap, and Paws,
the booking+shop site. No server and no LLM."""

import json
import re
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from pyhocon import ConfigFactory

from common.demo_calendar import half_term, inset_day, school_closures
from hearth import ops, relay
from hearth.seed import seed
from hearth.store import Store
from partners.booking import engine as booking
from partners.booking.site import load_site
from partners.booking.store import BookingStore
from partners.gateway import create_app
from partners.shop import engine as shop
from partners.shop.site import load_shop_site
from partners.shop.store import ShopStore
from scripts import build

NOW = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)      # Mon 30 Nov 2026
TODAY = NOW.date()
MOCK = {"MODEL": "mock", "OPENAI_API_KEY": "", "OPENAI_API_BASE": "", "FALLBACK_MODEL": ""}
PAWS = "http://127.0.0.1:8105"


@pytest.fixture
def store(tmp_path):
    return tmp_path / "partner.db"


# --- Leisure (T-701) ------------------------------------------------------------------------

def club(store, **over):
    args = {"serviceId": "holiday_club", "category": "child", "fromDate": TODAY.isoformat(),
            "toDate": (TODAY + timedelta(days=27)).isoformat(), "age": 7, **over}
    return booking.find_slots(load_site("leisure"), BookingStore(store), args, NOW)


def test_t701_demo_calendar_matches_hearths_seed():
    doc = seed(TODAY)
    terms = {t["kind"]: t for t in doc["schoolTerms"]}
    assert terms["inset"]["date"] == inset_day(TODAY).isoformat()
    assert (terms["half_term"]["from"], terms["half_term"]["to"]) == tuple(d.isoformat() for d in half_term(TODAY))
    assert len(school_closures(TODAY)) == 6


def test_ptn_3_holiday_club_only_on_closure_days(store):
    days = {s["dateIso"] for s in club(store)["slots"]}
    assert days and days <= school_closures(TODAY)
    later = club(store, fromDate=half_term(TODAY)[0].isoformat(),
                 toDate=half_term(TODAY)[1].isoformat())["slots"]
    assert {s["dateIso"] for s in later} == {(half_term(TODAY)[0] + timedelta(days=i)).isoformat() for i in range(5)}


def test_ptn_3_holiday_club_age_and_childcare(store):
    site, db = load_site("leisure"), BookingStore(store)
    slot = club(store)["slots"][0]
    args = {"slotId": slot["slotId"], "serviceId": "holiday_club", "category": "child",
            "expectedPriceP": 3200}
    assert booking.hold(site, db, args, NOW)["reason"] == "age_required"
    assert booking.hold(site, db, {**args, "age": 12}, NOW)["reason"] == "age_out_of_range"
    held = booking.hold(site, db, {**args, "age": 7}, NOW)
    status = booking.hold_status(db, held["holdId"], NOW)
    assert status["childcare"] is True and status["priceLabel"] == "£32.00"


def test_ptn_3_swimming_is_a_10_week_course(store):
    result = booking.find_slots(load_site("leisure"), BookingStore(store),
                                {"serviceId": "swim_stage_2", "category": "child", "fromDate": TODAY.isoformat(),
                                 "toDate": (TODAY + timedelta(days=13)).isoformat(), "age": 6}, NOW)
    first = result["slots"][0]
    assert first["sessions"] == 10 and first["priceLabel"] == "£65.00"
    assert date.fromisoformat(first["lastDateIso"]) - date.fromisoformat(first["dateIso"]) == timedelta(weeks=9)


def test_t701_first_sentence_has_no_digits(tmp_path):
    assert build.build(tmp_path, MOCK) == []
    path = tmp_path / "servers" / "harrowmere" / "registries" / "harrowmere_leisure.hocon"
    tools = {t["name"]: t for t in ConfigFactory.parse_file(str(path))["tools"]}
    first = tools["harrowmere_leisure_assistant"]["instructions"].strip().split("\n")[0]
    assert "swimming lessons" in first and not re.search(r"\d", first)      # PLT-NET-005
    assert "age" in tools["hold_slot"]["function"]["parameters"]["properties"]


def test_t701_booked_holiday_club_closes_the_holiday_gap(isolated_hearth_db):
    db = Store(isolated_hearth_db)
    ops.load_demo(db, "default", TODAY)
    inset = inset_day(TODAY).isoformat()
    gaps = lambda: [i for i in ops.today_view(db, "default", TODAY)["briefing"] if i["kind"] == "holiday_gap"]  # noqa: E731
    assert any(g["dueIso"] == inset for g in gaps())
    watch = {"hold_id": "a" * 32, "partner": "leisure", "summary": "Holiday Club, Child", "date_iso": inset,
             "record_id": None}
    status = {"ok": True, "status": "confirmed", "ref": "HLE-1234", "dateIso": inset, "childcare": True,
              "serviceName": "Holiday Club", "start": "08:30", "end": "16:30", "summary": "Holiday Club, Child"}
    result = ops.log_booking(db, "default", watch, status)
    assert result["ok"]
    event = db.load("default")["events"][-1]
    assert (event["kind"], event["date"], event["title"]) == ("childcare", inset, "Holiday Club (Harrowmere Leisure)")
    assert not any(g["dueIso"] == inset for g in gaps())
    assert ops.undo(db, "default", result["undoId"])["ok"]                    # one Undo removes both
    assert all(e.get("source") != "leisure" for e in db.load("default")["events"])


# --- Outfitters (T-702) ---------------------------------------------------------------------

def test_ptn_4_sizes_and_gift_wrap(store):
    site, db = load_shop_site("outfitters"), ShopStore(store)
    found = shop.search(site, db, {"terms": ["sweatshirt"]}, NOW)["results"][0]
    assert found["productId"] == "sweatshirt_blue" and any(v["label"] == "Age 7-8" for v in found["variants"])
    sold_out = next(v for p in site["products"] if p["variants"] for v in p["variants"] if v["stock"] == 0)
    product = next(p for p in site["products"] if p["variants"] and sold_out in p["variants"])
    lines = [{"productId": product["id"], "variantId": sold_out["id"], "qty": 1}]
    assert shop.price_lines(site, db, {"lines": lines}, NOW)["refusals"][0]["reason"] == "out_of_stock"
    polo = next(p for p in site["products"] if p["id"] == "polo_white")
    size = next(v["id"] for v in polo["variants"] if v["stock"] >= 2)
    priced = shop.price_lines(site, db, {"lines": [{"productId": "polo_white", "variantId": size, "qty": 2}],
                                         "giftWrap": True}, NOW)
    assert priced["refusals"] == []
    assert (priced["subtotalP"], priced["deliveryP"], priced["giftWrapP"], priced["totalP"]) == (1200, 395, 300, 1895)
    assert len(site["products"]) >= 40 and sum(1 for p in site["products"] if p["variants"]) >= 30   # SHP-DATA-003


def test_t702_non_food_shop(tmp_path):
    site = load_shop_site("outfitters")
    assert shop.sells_food(site) is False and shop.get_info(site)["food"] is False
    assert shop.sells_food(load_shop_site("larder")) is True
    assert build.build(tmp_path, MOCK) == []
    path = tmp_path / "servers" / "harrowmere" / "registries" / "harrowmere_outfitters.hocon"
    tools = {t["name"]: t for t in ConfigFactory.parse_file(str(path))["tools"]}
    text = tools["harrowmere_outfitters_assistant"]["instructions"]
    assert "which sizes are in stock" in text and "freeFrom" not in text and "Gift wrap costs £3.00" in text
    assert "giftWrap" in tools["price_basket"]["function"]["parameters"]["properties"]
    assert "variantId" in tools["price_basket"]["function"]["parameters"]["properties"]["lines"]["items"]["properties"]


# --- Paws (T-703) ---------------------------------------------------------------------------

@pytest.fixture
def paws(tmp_path):
    return TestClient(create_app("paws", data_path=tmp_path / "paws.db"), base_url=PAWS)


def test_ptn_5_pages_and_info(paws):
    for path in ("/", "/confirm", "/shop", "/shop/confirm", "/shop/assets/shop.js", "/assets/booking.js"):
        assert paws.get(path).status_code == 200, path
    assert 'href="/shop">Pet shop</a>' in paws.get("/").text
    assert 'src="/shop/assets/shop.js"' in paws.get("/shop").text
    info = paws.get("/api/info").json()
    assert {s["id"] for s in info["services"]} == {"dog_boarding", "cat_boarding", "grooming"}
    assert info["shop"]["delivery"]["minOrderLabel"] == "£10.00" and info["shop"]["food"] is False


def test_ptn_5_booking_and_shop_holds_dispatch(paws, tmp_path):
    bsite, ssite = load_site("paws"), load_shop_site("paws")
    bstore, sstore = BookingStore(tmp_path / "paws.db"), ShopStore(tmp_path / "paws.db")
    start = date.today() + timedelta(days=10)
    stays = booking.find_slots(bsite, bstore, {"serviceId": "dog_boarding", "category": "dog", "nights": 3,
                                               "fromDate": start.isoformat(), "toDate": start.isoformat()})
    stay = stays["slots"][0]
    assert stay["priceLabel"] == "£84.00"
    stay_hold = booking.hold(bsite, bstore, {"slotId": stay["slotId"], "serviceId": "dog_boarding",
                                            "category": "dog", "expectedPriceP": 8400})
    quote = shop.price_lines(ssite, sstore, {"lines": [{"productId": "dog_bed_medium", "qty": 1}]}, quote=True)
    slot = shop.delivery_slots(ssite, sstore, {})["slots"][0]
    basket_hold = shop.hold_basket(ssite, sstore, {"basketId": quote["basketId"], "slotId": slot["slotId"],
                                                   "expectedTotalP": quote["totalP"]})
    assert basket_hold["confirmUrl"].startswith(f"{PAWS}/shop/confirm?hold=")
    assert stay_hold["confirmUrl"].startswith(f"{PAWS}/confirm?hold=")
    H = {"Origin": PAWS}
    assert "confirmPath" not in paws.get(f"/api/holds/{stay_hold['holdId']}").json()
    assert paws.get(f"/api/holds/{basket_hold['holdId']}").json()["confirmPath"] == "/shop/confirm"
    booked = paws.post(f"/api/holds/{stay_hold['holdId']}/confirm", headers=H,
                       json={"name": "Ann Example", "email": "ann@mail.example"}).json()
    ordered = paws.post(f"/api/holds/{basket_hold['holdId']}/confirm", headers=H,
                        json={"name": "Ann Example", "address": "1 Row", "postcode": "ZZ99 9ZZ"}).json()
    assert re.fullmatch(r"HPA-\d{4}", booked["ref"]) and re.fullmatch(r"HPA-\d{5}", ordered["ref"])
    assert paws.post("/api/lookup", headers=H, json={"ref": booked["ref"], "lastName": "Example"}).json()["ok"]
    assert paws.post("/api/lookup", headers=H, json={"orderNo": ordered["ref"], "postcode": "ZZ99 9ZZ"}).json()["ok"]
    unknown = "0" * 32
    assert paws.post(f"/api/holds/{unknown}/decline", headers=H, json={}).status_code == 404


def test_t703_network_has_both_tool_sets(tmp_path):
    assert build.build(tmp_path, MOCK) == []
    server = tmp_path / "servers" / "harrowmere"
    tools = {t["name"]: t for t in ConfigFactory.parse_file(str(server / "registries" / "harrowmere_paws.hocon"))["tools"]}
    front = tools["harrowmere_paws_assistant"]
    assert front["tools"] == ["get_business_info", "find_slots", "hold_slot", "get_shop_info", "search_products",
                              "get_delivery_slots", "price_basket", "hold_basket"]
    first = front["instructions"].strip().split("\n")[0]
    assert first.startswith("You are the assistant for Harrowmere Paws, a fictional pet care business")
    assert "You never complete a booking or place an order" in front["instructions"]
    assert {p.name for p in (server / "coded_tools" / "harrowmere_paws").iterdir()} >= {"booking_tools.py",
                                                                                       "shop_tools.py"}


def test_t703_shop_section_only_for_booking_and_shop(tmp_path, monkeypatch):
    data = json.loads((load_site.__globals__["SITES_DIR"] / "paws" / "site.json").read_text(encoding="utf-8"))
    sites = tmp_path / "sites"
    (sites / "dental").mkdir(parents=True)
    dental = json.loads((load_site.__globals__["SITES_DIR"] / "dental" / "site.json").read_text(encoding="utf-8"))
    (sites / "dental" / "site.json").write_text(json.dumps({**dental, "shop": data["shop"]}), encoding="utf-8")
    with pytest.raises(Exception, match="only for booking\\+shop"):
        load_site("dental", sites_dir=sites)


# --- Hearth's relay links a shop hold to its own confirm page -------------------------------

def test_t703_relay_uses_the_partners_confirm_path():
    hold = "b" * 32

    class Fake:
        def __call__(self, request):
            import httpx
            if request.url.path.endswith("/streaming_chat"):
                line = json.dumps({"response": {"type": "AGENT_FRAMEWORK", "text": f"Held {hold}"}})
                return httpx.Response(200, text=line + "\n")
            return httpx.Response(200, json={"ok": True, "status": "held", "summary": "Order, 1 item",
                                             "priceLabel": "£27.99", "dateIso": "2026-12-01",
                                             "confirmPath": PATH[0]})
    import httpx
    for path, expected in (("/shop/confirm", f"{PAWS}/shop/confirm?hold={hold}"),
                           ("//evil.example/confirm", f"{PAWS}/confirm?hold={hold}")):
        PATH = [path]
        found = relay._verified_hold({"host": "127.0.0.1", "servers": {}, "sites": []},
                                     {"port": 8105}, f"Held {hold}", httpx.MockTransport(Fake()))
        assert found["confirmUrl"] == expected
