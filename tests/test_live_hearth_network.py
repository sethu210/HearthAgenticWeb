"""T-202 / ARC-TEST: hearth_family_hub on a real neuro-san server, with the scripted mock LLM.

Opt-in (starts a server process): uv run pytest -m server
The scripted mock turns "call <tool> {json}" into a real tool call, so this checks the
HOCON loads, the wiring matches HUB-NET-001, the gateway's sly_data reaches coded tools
(also through a specialist), and assistant writes come back as an Undo event.
"""

import json
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from common.config import REPO_ROOT, load_config, server_url
from hearth import ops
from hearth.gateway import create_app
from hearth.store import Store
from scripts import build

pytestmark = pytest.mark.server
ORIGIN = "http://127.0.0.1:8080"
SCRIPTED = {"MODEL": "scripted", "OPENAI_API_KEY": "", "OPENAI_API_BASE": "", "FALLBACK_MODEL": ""}


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    config = load_config()
    port = config["servers"]["hearth"]["port"]
    if not port_free(port):
        pytest.skip(f"port {port} is in use; stop run_all.py first")
    root = tmp_path_factory.mktemp("live")
    assert build.build(root, SCRIPTED) == []
    db_path = root / "hearth.db"
    ops.load_demo(Store(db_path), "default")
    server_dir = root / "servers" / "hearth"
    env = {**os.environ,
           "PYTHONPATH": os.pathsep.join([str(server_dir), str(REPO_ROOT)]),
           "AGENT_HTTP_PORT": str(port), "AGENT_PORT": str(port),
           "AGENT_MANIFEST_FILE": str(server_dir / "registries" / "manifest.hocon"),
           "AGENT_TOOL_PATH": "coded_tools", "AGENT_SERVER_NAME": "hearth",
           "HEARTH_DB": str(db_path)}
    log = open(root / "server.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "common.ns_server"], env=env, cwd=REPO_ROOT,
                            stdout=log, stderr=subprocess.STDOUT)
    base = server_url(config, "hearth")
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
        client = TestClient(create_app(db_path=db_path), base_url=ORIGIN)
        yield {"base": base, "client": client, "store": Store(db_path)}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


def chat(stack, text: str) -> list[tuple[str, dict]]:
    response = stack["client"].post("/api/chat", headers={"Origin": ORIGIN}, timeout=90,
                                    json={"text": text, "sessionId": f"live-{time.monotonic_ns()}"})
    assert response.status_code == 200, response.text
    return [(b.split("\n")[0][7:], json.loads(b.split("\n")[1][6:]))
            for b in response.text.strip().split("\n\n")]


def answer(events) -> str:
    return next(d["text"] for e, d in events if e == "answer")


def test_t202_network_listed_and_connectivity(stack):
    names = [a["agent_name"] for a in httpx.get(f"{stack['base']}/api/v1/list").json()["agents"]]
    assert "hearth_family_hub" in names
    info = httpx.get(f"{stack['base']}/api/v1/hearth_family_hub/connectivity").json()["connectivity_info"]
    wiring = {c["origin"]: set(c.get("tools", [])) for c in info}
    assert wiring["hearth_assistant"] == {"school_letter_reader", "appointments_agent", "shopping_agent",
                                          "get_household_overview", "get_records", "find_free_slots",
                                          "add_timeline_items", "update_record"}
    assert wiring["appointments_agent"] == {"booking_partner_call"}
    assert wiring["shopping_agent"] == {"shop_partner_call"}


def test_arc_net_004_sly_data_reaches_coded_tool(stack):
    text = answer(chat(stack, 'call get_records {"section": "pets"}'))
    assert text.startswith("tool get_records:") and "Biscuit" in text


def test_hub_act_001_overview_through_server(stack):
    text = answer(chat(stack, 'call get_household_overview {"reason": "test"}'))
    payload = json.loads(text.split(":", 1)[1])
    assert payload["ok"] and {m["firstName"] for m in payload["members"]} == {"Sam", "Alex", "Maya", "Leo"}
    assert "transactions" not in payload


def test_hub_ops_003_write_reports_undo(stack):
    events = chat(stack, 'call add_timeline_items {"items": [{"type": "task", "title": "Live test task", '
                         '"date": "2026-12-02", "memberId": "m1"}]}')
    changes = [d for e, d in events if e == "changes"]
    assert changes and changes[0]["items"][0]["label"] == "Added 1 item"
    undo_id = changes[0]["items"][0]["undoId"]
    assert ops.undo(stack["store"], "default", undo_id)["ok"]


def test_arc_net_004_sly_data_reaches_specialists_tool(stack):
    events = chat(stack, 'call appointments_agent {"request": "call booking_partner_call '
                         '{\\"partner\\": \\"dental\\", \\"request\\": \\"check-up for 1 child aged 7\\"}"}')
    # The relay ran with the household found (T-401): it answered not_allowed, so the gateway added an
    # Allow card (since T-807 the gateway rewrites the text about allowing, so the card is the evidence).
    cards = next(d.get("cards", []) for e, d in events if e == "answer")
    assert {"type": "allow", "partner": "dental", "partnerName": "Harrowmere Family Dental"} in cards


def test_front_agent_cannot_call_specialist_tools_directly(stack):
    text = answer(chat(stack, 'call booking_partner_call {"partner": "dental", "request": "x"}'))
    assert "not a valid tool" in text
