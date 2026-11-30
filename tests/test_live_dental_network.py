"""T-304 / ARC-TEST-004: hullbridge_family_dental on a real neuro-san server (scripted mock LLM).

Opt-in (starts a server process): uv run pytest -m server
Checks the rendered network and per-site shim load on 8300, the wiring matches BKG-NET-001,
and a hold made by the agent is confirmed on the partner's own REST route (ARC-HITL-002).
"""

import json
import os
import socket
import subprocess
import sys
import time
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from common.config import REPO_ROOT, load_config, server_url
from partners.gateway import create_app
from scripts import build

pytestmark = pytest.mark.server
ORIGIN = "http://127.0.0.1:8101"
SCRIPTED = {"MODEL": "scripted", "OPENAI_API_KEY": "", "OPENAI_API_BASE": "", "FALLBACK_MODEL": ""}


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    config = load_config()
    port = config["servers"]["hullbridge"]["port"]
    if not port_free(port):
        pytest.skip(f"port {port} is in use; stop run_all.py first")
    root = tmp_path_factory.mktemp("live")
    assert build.build(root, SCRIPTED) == []
    data = root / "partners"
    server_dir = root / "servers" / "hullbridge"
    env = {**os.environ,
           "PYTHONPATH": os.pathsep.join([str(server_dir), str(REPO_ROOT)]),
           "AGENT_HTTP_PORT": str(port), "AGENT_PORT": str(port),
           "AGENT_MANIFEST_FILE": str(server_dir / "registries" / "manifest.hocon"),
           "AGENT_TOOL_PATH": "coded_tools", "AGENT_SERVER_NAME": "hullbridge",
           "PARTNER_DATA_DIR": str(data)}
    log = open(root / "server.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "common.ns_server"], env=env, cwd=REPO_ROOT,
                            stdout=log, stderr=subprocess.STDOUT)
    base = server_url(config, "hullbridge")
    try:
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"{base}/api/v1/list", timeout=5).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.5)
        else:
            pytest.fail("neuro-san did not start; see " + str(root / "server.log"))
        client = TestClient(create_app("dental", data_path=data / "dental.db"), base_url=ORIGIN)
        yield {"base": base, "client": client}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


def chat(stack, text: str) -> str:
    response = stack["client"].post("/api/chat", headers={"Origin": ORIGIN}, timeout=90,
                                    json={"text": text, "sessionId": f"live-{time.monotonic_ns()}"})
    assert response.status_code == 200, response.text
    events = [(b.split("\n")[0][7:], json.loads(b.split("\n")[1][6:])) for b in response.text.strip().split("\n\n")]
    return next(d["text"] for e, d in events if e == "answer")


def tool_result(text: str, name: str) -> dict:
    assert text.startswith(f"tool {name}:"), text[:200]
    return json.loads(text.split(":", 1)[1])


def test_t304_network_listed_and_connectivity(stack):
    names = [a["agent_name"] for a in httpx.get(f"{stack['base']}/api/v1/list").json()["agents"]]
    assert "hullbridge_family_dental" in names
    info = httpx.get(f"{stack['base']}/api/v1/hullbridge_family_dental/connectivity").json()["connectivity_info"]
    wiring = {c["origin"]: set(c.get("tools", [])) for c in info}
    assert wiring["hullbridge_dental_assistant"] == {"get_business_info", "find_slots", "hold_slot"}


def test_bkg_act_001_info_through_server(stack):
    info = tool_result(chat(stack, 'call get_business_info {"reason": "test"}'), "get_business_info")
    assert info["name"] == "Hullbridge Family Dental" and info["todayIso"] == date.today().isoformat()


def test_arc_hitl_agent_holds_person_confirms(stack):
    start = date.today() + timedelta(days=3)
    args = {"serviceId": "check_up", "category": "child", "fromDate": start.isoformat(),
            "toDate": (start + timedelta(days=6)).isoformat(), "earliest": "15:30"}
    found = tool_result(chat(stack, "call find_slots " + json.dumps(args)), "find_slots")
    assert found.get("ok"), found
    slots = found["slots"]
    rest = stack["client"].post("/api/slots", json=args, headers={"Origin": ORIGIN}).json()["slots"]
    assert slots and slots == rest                                     # same engine, same data file
    slot = slots[0]
    held = tool_result(chat(stack, "call hold_slot " + json.dumps(
        {"slotId": slot["slotId"], "serviceId": "check_up", "category": "child",
         "expectedPriceP": slot["priceP"]})), "hold_slot")
    assert held["ok"] and held["confirmUrl"].startswith(ORIGIN + "/confirm?hold=")
    hold_id = held["holdId"]
    client = stack["client"]
    assert client.get(f"/api/holds/{hold_id}").json()["status"] == "held"
    done = client.post(f"/api/holds/{hold_id}/confirm", headers={"Origin": ORIGIN},
                       json={"name": "Robin Ashdown", "email": "robin@mail.example"}).json()
    assert done["ok"]
    status = client.get(f"/api/holds/{hold_id}").json()
    assert status["status"] == "confirmed" and status["ref"] == done["ref"] and "Robin" not in str(status)


def test_arc_partner_002_no_booking_tool(stack):
    text = chat(stack, 'call book_slot {"slotId": "x"}')
    assert "not a valid tool" in text
