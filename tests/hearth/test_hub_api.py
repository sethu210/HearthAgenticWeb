"""HUB-ARCH-003 / HUB-OPS / HUB-DATA-003: every REST route works with the neuro-san server down."""

import httpx
import pytest
from fastapi.testclient import TestClient

from hearth.gateway import create_app

ORIGIN = "http://127.0.0.1:8080"


def server_down(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused", request=request)


@pytest.fixture
def client(tmp_path):
    app = create_app(db_path=tmp_path / "api.db", transport=httpx.MockTransport(server_down))
    with TestClient(app, base_url=ORIGIN) as test_client:
        yield test_client


def post(client, path, body=None):
    return client.post(path, json=body if body is not None else {}, headers={"Origin": ORIGIN})


def test_hub_arch_003_first_run_then_demo(client):
    assert client.get("/api/info").json()["household"] is False
    assert client.get("/api/state").json() == {"ok": True, "state": None}
    assert client.get("/api/today").status_code == 404
    assert post(client, "/api/demo").json()["ok"]
    assert client.get("/api/info").json()["household"] is True


def test_hub_arch_003_all_routes_with_server_down(client):
    post(client, "/api/demo")
    for path in ("/api/state", "/api/today", "/api/agenda", "/api/agenda?start=2026-12-01&days=7",
                 "/api/money", "/api/overview", "/api/records/checkups", "/api/records/providers",
                 "/api/records/money_summary", "/api/export", "/api/calendar.ics", "/health", "/"):
        response = client.get(path)
        assert response.status_code == 200, path
    assert client.get("/health").json()["assistant"] == "down"
    assert client.get("/api/calendar.ics").headers["content-type"].startswith("text/calendar")
    assert "attachment" in client.get("/api/export").headers["content-disposition"]

    added = post(client, "/api/records/events", {"record": {"date": "2026-12-04", "title": "Fair"}}).json()
    assert added["ok"] and added["undoId"]
    assert post(client, "/api/undo", {"undoId": added["undoId"]}).json()["ok"]
    assert post(client, "/api/records/pets/delete", {"id": "p1"}).json()["ok"]
    assert post(client, "/api/value/pantry", {"value": ["rice"]}).json()["ok"]
    assert post(client, "/api/value/budgets", {"value": {"weeklySpendP": 40000}}).json()["ok"]
    assert post(client, "/api/update", {"op": "task_done", "id": "t1"}).json()["ok"]
    preview = post(client, "/api/money/csv/preview",
                   {"text": "Date,Description,Amount\n20/11/2026,CAFE,-3.50\n"}).json()
    assert preview["ok"] and preview["new"] == 1
    assert post(client, "/api/money/transactions", {"transactions": preview["transactions"]}).json()["added"] == 1
    assert post(client, "/api/money/override", {"desc": "CAFE", "category": "eating_out"}).json()["ok"]
    assert post(client, "/api/money/meter",
                {"reading": {"kind": "gas", "date": "2026-11-20", "reading": 100}}).json()["ok"]
    assert post(client, "/api/receipt/clear").json()["ok"]
    exported = client.get("/api/export").json()
    assert post(client, "/api/import", {"doc": exported}).json()["ok"]
    assert post(client, "/api/start-empty").json()["ok"]
    assert post(client, "/api/money/transactions/clear").json()["ok"]

    chat = post(client, "/api/chat", {"text": "hello", "sessionId": "session-1234"})
    assert chat.status_code == 503 and chat.json()["reason"] == "assistant_offline"


def test_hub_ops_001_refusal_is_400_with_reason(client):
    post(client, "/api/demo")
    response = post(client, "/api/records/events", {"record": {"date": "bad", "title": "x"}})
    assert response.status_code == 400
    assert response.json() == {"ok": False, "reason": "bad_date", "field": "events.date"}
    assert post(client, "/api/records/transactions", {"record": {}}).json()["reason"] == "unknown_section"


def test_hub_data_003_delete_all_needs_confirm_and_clears_chat(client):
    post(client, "/api/demo")
    client.app.state.sessions.put("session-1234", {"x": 1})
    assert post(client, "/api/delete-all").json()["reason"] == "confirm_required"
    assert post(client, "/api/delete-all", {"confirm": True}).json()["ok"]
    assert client.get("/api/state").json()["state"] is None
    assert client.app.state.sessions.contexts == {}


def test_plt_sec_013_writes_need_same_origin(client):
    response = client.post("/api/demo", json={}, headers={"Origin": "http://evil.example"})
    assert response.status_code == 403
    response = client.post("/api/demo", content="x", headers={"Origin": ORIGIN, "Content-Type": "text/plain"})
    assert response.status_code == 415


def test_hub_ui_003_csv_route_accepts_large_body(client):
    post(client, "/api/demo")
    rows = "".join(f"{1 + i % 28:02d}/10/2026,SHOP {i},-1.00\n" for i in range(3000))
    response = post(client, "/api/money/csv/preview", {"text": "Date,Description,Amount\n" + rows})
    assert response.status_code == 200 and response.json()["ok"]
    big_chat = post(client, "/api/records/events", {"record": {"title": "x" * 70000}})
    assert big_chat.status_code == 413
