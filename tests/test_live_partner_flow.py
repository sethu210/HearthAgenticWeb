"""T-401..T-404 and T-504 end to end on real processes, keyless (scripted mock LLM, ARC-TEST-004).

Opt-in: uv run pytest -m server
Starts the hearth (8200) and harrowmere (8300) neuro-san servers and the Dental (8101) and
Larder (8102) and Leisure (8103) gateways.
Dental: Hearth's front agent -> appointments_agent -> booking_partner_call relay -> Dental's
network -> hold_slot; the relay verifies the hold with Dental's gateway; Hearth's chat answer
carries the confirm card; the parent confirms on Dental's REST route; the watcher logs it.
Larder: the same through shopping_agent -> shop_partner_call -> price_basket (a basketId),
then hold_basket by basketId in a later message, confirmed on the Larder's REST route.
"""

import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import time
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from common.config import REPO_ROOT, load_config, server_url
from hearth import leakcheck, ops, watcher
from hearth.gateway import create_app
from hearth.store import Store
from partners.booking import engine
from partners.booking.site import load_site
from common.demo_calendar import inset_day
from partners.booking.store import BookingStore
from partners.gateway import create_app as partner_app
from partners.shop import engine as shop_engine
from partners.shop.site import load_shop_site
from partners.shop.store import ShopStore
from scripts import build

pytestmark = pytest.mark.server
HEARTH = "http://127.0.0.1:8080"
DENTAL = "http://127.0.0.1:8101"
LARDER = "http://127.0.0.1:8102"
LEISURE = "http://127.0.0.1:8103"
SCRIPTED = {"MODEL": "scripted", "OPENAI_API_KEY": "", "OPENAI_API_BASE": "", "FALLBACK_MODEL": ""}
SEED_WORDS = ("Maya", "Leo", "Sam", "Alex", "Biscuit")


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def wait(url: str, procs, logs) -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=5).status_code == 200:
                return
        except httpx.HTTPError:
            time.sleep(0.5)
        if any(p.poll() is not None for p in procs):
            break
    pytest.fail(f"{url} did not start; see {logs}")


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    config = load_config()
    ports = [config["servers"]["hearth"]["port"], config["servers"]["harrowmere"]["port"], 8101, 8102, 8103]
    if not all(port_free(p) for p in ports):
        pytest.skip("ports 8200/8300/8101-8103 are in use; stop run_all.py first")
    root = tmp_path_factory.mktemp("flow")
    assert build.build(root, SCRIPTED) == []
    hearth_db, data = root / "hearth.db", root / "partners"
    ops.load_demo(Store(hearth_db), "default")
    base_env = {**os.environ, "HEARTH_DB": str(hearth_db), "PARTNER_DATA_DIR": str(data)}
    procs, logs = [], []
    for server in ("hearth", "harrowmere"):
        server_dir = root / "servers" / server
        port = str(config["servers"][server]["port"])
        env = {**base_env, "PYTHONPATH": os.pathsep.join([str(server_dir), str(REPO_ROOT)]),
               "AGENT_HTTP_PORT": port, "AGENT_PORT": port, "AGENT_SERVER_NAME": server,
               "AGENT_MANIFEST_FILE": str(server_dir / "registries" / "manifest.hocon"),
               "AGENT_TOOL_PATH": "coded_tools"}
        log = open(root / f"{server}.log", "w", encoding="utf-8")
        logs.append(log)
        procs.append(subprocess.Popen([sys.executable, "-m", "common.ns_server"], env=env, cwd=REPO_ROOT,
                                      stdout=log, stderr=subprocess.STDOUT))
    for site_id, port in (("dental", "8101"), ("larder", "8102"), ("leisure", "8103")):
        log = open(root / f"{site_id}.log", "w", encoding="utf-8")
        logs.append(log)
        procs.append(subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "--factory", "partners.gateway:create_app", "--host", "127.0.0.1",
             "--port", port, "--log-level", "warning"],
            env={**base_env, "PYTHONPATH": str(REPO_ROOT), "PARTNER_SITE_ID": site_id}, cwd=REPO_ROOT,
            stdout=log, stderr=subprocess.STDOUT))
    try:
        for server in ("hearth", "harrowmere"):
            wait(f"{server_url(config, server)}/api/v1/list", procs, root)
        wait(f"{DENTAL}/health", procs, root)
        wait(f"{LARDER}/health", procs, root)
        wait(f"{LEISURE}/health", procs, root)
        store = Store(hearth_db)
        yield {"root": root, "store": store, "data": data,
               "hearth": TestClient(create_app(db_path=hearth_db, watch=False), base_url=HEARTH),
               "dental": TestClient(partner_app("dental", data_path=data / "dental.db"), base_url=DENTAL),
               "larder": TestClient(partner_app("larder", data_path=data / "larder.db"), base_url=LARDER),
               "leisure": TestClient(partner_app("leisure", data_path=data / "leisure.db"), base_url=LEISURE)}
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
        for log in logs:
            log.close()


def chat(stack, text: str) -> dict:
    response = stack["hearth"].post("/api/chat", headers={"Origin": HEARTH},
                                    json={"text": text, "sessionId": f"flow-{time.monotonic_ns()}"})
    assert response.status_code == 200, response.text
    events = [(b.split("\n")[0][7:], json.loads(b.split("\n")[1][6:])) for b in response.text.strip().split("\n\n")]
    return next(d for e, d in events if e == "answer")


def hold_message(slot: dict) -> str:
    inner = "call hold_slot " + json.dumps({"slotId": slot["slotId"], "serviceId": "check_up",
                                           "category": "child", "expectedPriceP": slot["priceP"]},
                                          separators=(",", ":"))
    assert len(inner) <= 140
    mid = "call booking_partner_call " + json.dumps({"partner": "dental", "request": inner, "recordId": "c1"})
    return "call appointments_agent " + json.dumps({"request": mid})


def first_slot(stack) -> dict:
    start = date.today() + timedelta(days=3)
    return engine.find_slots(load_site("dental"), BookingStore(stack["data"] / "dental.db"),
                             {"serviceId": "check_up", "category": "child", "fromDate": start.isoformat(),
                              "toDate": (start + timedelta(days=6)).isoformat()})["slots"][0]


def test_hub_priv_004_not_allowed_gives_allow_card(stack):
    answer = chat(stack, hold_message(first_slot(stack)))
    assert answer["text"].endswith("it then carries on with this request by itself.")   # T-807
    assert {"type": "allow", "partner": "dental", "partnerName": "Harrowmere Family Dental"} in answer["cards"]
    assert stack["store"].watches("default") == []


def test_arc_hitl_hold_confirm_and_log(stack):
    store = stack["store"]
    ops.set_partner_allowed(store, "default", "dental", True)
    slot = first_slot(stack)
    answer = chat(stack, hold_message(slot))
    confirm = [c for c in answer["cards"] if c["type"] == "confirm"]
    assert len(confirm) == 1, answer
    card = confirm[0]
    assert card["confirmUrl"] == f"{DENTAL}/confirm?hold={card['holdId']}"
    assert card["partnerName"] == "Harrowmere Family Dental"

    # The parent books on Dental's own confirm route (ARC-HITL-002).
    done = stack["dental"].post(f"/api/holds/{card['holdId']}/confirm", headers={"Origin": DENTAL},
                                json={"name": "Robin Ashdown", "email": "robin@mail.example"}).json()
    assert done["ok"]

    async def watch_once():
        async with httpx.AsyncClient() as http:
            return await watcher.check_once(store, http)
    changed = asyncio.run(watch_once())
    assert changed[0]["status"] == "confirmed" and changed[0]["ref"] == done["ref"]
    doc = store.load("default")
    assert doc["bookings"][-1]["ref"] == done["ref"]
    assert next(c for c in doc["checkups"] if c["id"] == "c1")["bookedFor"] == slot["dateIso"]
    assert "Robin" not in json.dumps(doc)                                     # ARC-PRIV-003


def shop_message(inner: str) -> str:
    assert len(inner) <= 140
    mid = "call shop_partner_call " + json.dumps({"partner": "larder", "request": inner})
    return "call shopping_agent " + json.dumps({"request": mid})


def watch_once(store):
    async def go():
        async with httpx.AsyncClient() as http:
            return await watcher.check_once(store, http)
    return asyncio.run(go())


def test_t504_price_then_hold_basket_and_order(stack):
    store = stack["store"]
    ops.set_partner_allowed(store, "default", "larder", True)
    lines = [{"productId": "olive_oil_500ml", "qty": 4}]                  # £18.00 + £3.50 delivery
    inner = "call price_basket " + json.dumps({"lines": lines}, separators=(",", ":"))
    priced = chat(stack, shop_message(inner))
    basket_id = re.search(r"\bQ\d{6}\b", priced["text"]).group(0)      # the shop's answer, relayed
    assert "2150" in priced["text"] and not [c for c in priced["cards"] if c["type"] == "confirm"]

    # A later message holds exactly that basket and a slot the shop offered (HUB-NET-004).
    site, larder_db = load_shop_site("larder"), ShopStore(stack["data"] / "larder.db")
    slot = shop_engine.delivery_slots(site, larder_db, {})["slots"][0]
    inner = "call hold_basket " + json.dumps({"basketId": basket_id, "slotId": slot["slotId"],
                                              "expectedTotalP": 2150}, separators=(",", ":"))
    answer = chat(stack, shop_message(inner))
    card = next(c for c in answer["cards"] if c["type"] == "confirm")
    assert card["confirmUrl"] == f"{LARDER}/confirm?hold={card['holdId']}"
    assert (card["partnerName"], card["priceLabel"]) == ("Harrowmere Larder", "£21.50")

    done = stack["larder"].post(f"/api/holds/{card['holdId']}/confirm", headers={"Origin": LARDER},
                                json={"name": "Robin Ashdown", "address": "2 Fictional Row",
                                      "postcode": "ZZ99 9ZZ"}).json()
    assert done["ok"]
    changed = watch_once(store)
    assert {"holdId": card["holdId"], "status": "confirmed", "ref": done["ref"]}.items() <= changed[0].items()
    doc = store.load("default")
    assert doc["bookings"][-1]["ref"] == done["ref"] and doc["bookings"][-1]["date"] == slot["dateIso"]
    assert doc["undo"][-1]["label"] == f"Ordered at Harrowmere Larder ({done['ref']})"
    assert "Robin" not in json.dumps(doc) and "ZZ99 9ZZ" not in json.dumps(doc)    # ARC-PRIV-003


def test_t701_demo_step_5_holiday_club_on_inset_day(stack):
    """DESIGN demo step 5: "Friday is INSET day, book a holiday club for Maya" (keyless)."""
    store = stack["store"]
    ops.set_partner_allowed(store, "default", "leisure", True)
    inset = inset_day(date.today()).isoformat()
    slot = engine.find_slots(load_site("leisure"), BookingStore(stack["data"] / "leisure.db"),
                             {"serviceId": "holiday_club", "category": "child", "fromDate": inset, "toDate": inset,
                              "age": 7})["slots"][0]
    inner = "call hold_slot " + json.dumps({"slotId": slot["slotId"], "serviceId": "holiday_club", "category": "child",
                                           "expectedPriceP": 3200, "age": 7}, separators=(",", ":"))
    assert len(inner) <= 140
    mid = "call booking_partner_call " + json.dumps({"partner": "leisure", "request": inner})
    answer = chat(stack, "call appointments_agent " + json.dumps({"request": mid}))
    card = next(c for c in answer["cards"] if c["type"] == "confirm")
    assert (card["partnerName"], card["priceLabel"]) == ("Harrowmere Leisure", "£32.00")
    done = stack["leisure"].post(f"/api/holds/{card['holdId']}/confirm", headers={"Origin": LEISURE},
                                 json={"name": "Robin Ashdown", "email": "robin@mail.example"}).json()
    assert done["ok"]
    watch_once(store)
    doc = store.load("default")
    assert doc["bookings"][-1]["ref"] == done["ref"]
    assert any(e["kind"] == "childcare" and e["date"] == inset for e in doc["events"])     # the gap is closed
    assert not any(i["kind"] == "holiday_gap" and i["dueIso"] == inset
                   for i in ops.today_view(store, "default")["briefing"])


def test_arc_test_003_no_seed_names_reach_the_partner(stack):
    root = stack["root"]
    logs = [root / "harrowmere.log", root / "dental.log", root / "larder.log", root / "leisure.log"]
    result = leakcheck.check(stack["store"].load("default"), logs)
    assert set(SEED_WORDS) <= set(result["words"])
    assert result["relayCalls"] > 0            # the flow above really went through the relay
    assert result["ok"], result["leaks"]
