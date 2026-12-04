"""ARC-CHAT-001/003, ARC-NET-004, PLT-SEC-010..013: the shared gateway, with a fake neuro-san."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from hearth.gateway import create_app as create_hearth
from partners.gateway import create_app as create_partner

HEARTH = "http://127.0.0.1:8080"
SESSION = "session-0001"


def ndjson(*messages):
    return "\n".join(json.dumps({"response": m}) for m in messages) + "\n"


class FakeServer:
    """Records requests; answers like neuro-san's streaming_chat (application/json-lines)."""

    def __init__(self, reply=None, status=200, down=False):
        self.requests = []
        self.reply = reply
        self.status = status
        self.down = down

    def chats(self):
        return [r for r in self.requests if r.url.path.endswith("streaming_chat")]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused", request=request)
        self.requests.append(request)
        if request.url.path == "/api/v1/list":
            return httpx.Response(200, json={"agents": []})
        turn = len(self.chats())
        body = self.reply or ndjson(
            {"type": "AGENT", "text": "calling server_time", "origin": [{"tool": "ping_assistant"}]},
            {"type": "AGENT_FRAMEWORK", "text": f"pong {turn}", "chat_context": {"turn": turn}},
        )
        return httpx.Response(self.status, text=body,
                              headers={"content-type": "application/json-lines"})


def client_for(fake, factory=create_hearth, **kwargs):
    return TestClient(factory(transport=httpx.MockTransport(fake), **kwargs))


def post_chat(client, text="ping", session=SESSION, origin=HEARTH):
    return client.post("/api/chat", json={"text": text, "sessionId": session},
                       headers={"Origin": origin})


def events(response):
    out = []
    for block in response.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_arc_chat_001_streams_progress_and_answer():
    fake = FakeServer()
    response = post_chat(client_for(fake))
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert events(response) == [
        ("progress", {"type": "AGENT", "text": "calling server_time", "origin": "ping_assistant"}),
        ("answer", {"text": "pong 1", "cards": []}),       # Hearth: HUB-CHAT-002
    ]
    upstream = fake.chats()[-1]
    assert upstream.url.path == "/api/v1/hearth_family_hub/streaming_chat"
    assert json.loads(upstream.content)["user_message"] == {"text": "ping"}


def test_arc_net_004_gateway_sets_sly_data():
    fake = FakeServer()
    post_chat(client_for(fake))
    sly = json.loads(fake.chats()[-1].content)["sly_data"]
    assert sly["household_id"] == "default" and sly["allowed_partners"] == []
    assert len(sly["turn_id"]) == 32                        # new per message (relay limits, cards)
    post_chat(client_for(fake), session="session-0009")
    assert json.loads(fake.chats()[-1].content)["sly_data"]["turn_id"] != sly["turn_id"]


def test_arc_chat_001_chat_context_kept_per_session():
    fake = FakeServer()
    client = client_for(fake)
    post_chat(client)
    post_chat(client)
    post_chat(client, session="session-0002")
    bodies = [json.loads(r.content) for r in fake.chats()]
    assert "chat_context" not in bodies[0]
    assert bodies[1]["chat_context"] == {"turn": 1}
    assert "chat_context" not in bodies[2]


def test_arc_chat_001_reset_forgets_context():
    fake = FakeServer()
    client = client_for(fake)
    post_chat(client)
    client.post("/api/chat/reset", json={"sessionId": SESSION}, headers={"Origin": HEARTH})
    post_chat(client)
    assert "chat_context" not in json.loads(fake.chats()[-1].content)


def test_arc_chat_003_offline_is_503_not_crash():
    response = post_chat(client_for(FakeServer(down=True)))
    assert response.status_code == 503
    assert response.json() == {"ok": False, "reason": "assistant_offline"}


def test_arc_chat_003_health_reports_down_and_page_still_served():
    client = client_for(FakeServer(down=True))
    assert client.get("/health").json()["assistant"] == "down"
    page = client.get("/")
    assert page.status_code == 200 and "Ask Hearth" in page.text
    assert client.get("/common/chat.js").status_code == 200


def test_arc_chat_001_upstream_error_is_502():
    response = post_chat(client_for(FakeServer(status=500)))
    assert response.status_code == 502 and response.json()["reason"] == "assistant_error"


def test_arc_chat_001_no_final_message_reports_error():
    fake = FakeServer(reply=ndjson({"type": "AGENT", "text": "thinking"}))
    assert events(post_chat(client_for(fake)))[-1] == ("error", {"reason": "no_answer"})


@pytest.mark.parametrize("payload, reason", [
    ({"text": "", "sessionId": SESSION}, "text_required"),
    ({"text": "x" * 4001, "sessionId": SESSION}, "text_too_long"),
    ({"text": "hi", "sessionId": "short"}, "session_required"),
    ({"text": "hi"}, "session_required"),
])
def test_plt_sec_012_chat_input_limits(payload, reason):
    response = client_for(FakeServer()).post("/api/chat", json=payload, headers={"Origin": HEARTH})
    assert response.status_code == 400 and response.json()["reason"] == reason


def test_plt_sec_012_one_chat_in_flight_per_session():
    client = client_for(FakeServer())
    client.app.state.sessions.in_flight.add(SESSION)
    assert post_chat(client).status_code == 429


def test_plt_sec_013_rejects_cross_origin_and_non_json():
    client = client_for(FakeServer())
    assert post_chat(client, origin="http://127.0.0.1:8101").status_code == 403
    assert client.post("/api/chat", json={}).status_code == 403          # no Origin header
    form = client.post("/api/chat", content="text=hi",
                       headers={"Origin": HEARTH, "Content-Type": "application/x-www-form-urlencoded"})
    assert form.status_code == 415


def test_plt_sec_012_body_size_limit():
    client = client_for(FakeServer())
    big = json.dumps({"text": "x" * 70000, "sessionId": SESSION})
    response = client.post("/api/chat", content=big,
                           headers={"Origin": HEARTH, "Content-Type": "application/json"})
    assert response.status_code == 413


def test_plt_sec_011_security_headers_everywhere():
    client = client_for(FakeServer())
    for response in (client.get("/"), client.get("/health"), post_chat(client, origin="http://evil")):
        assert response.headers["content-security-policy"].startswith("default-src 'self'")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert "access-control-allow-origin" not in response.headers      # PLT-SEC-010


def test_plt_demo_001_partner_banner_and_network():
    fake = FakeServer()
    client = client_for(fake, factory=create_partner, site_id="dental")
    page = client.get("/")
    assert "Demo site: Harrowmere Family Dental is a fictional business" in page.text
    post_chat(client, origin="http://127.0.0.1:8101")
    assert fake.chats()[-1].url.path == "/api/v1/harrowmere_family_dental/streaming_chat"
    assert json.loads(fake.chats()[-1].content)["sly_data"] == {}


def test_partner_gateway_refuses_hub_id():
    with pytest.raises(ValueError):
        create_partner(site_id="hearth")
