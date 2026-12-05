"""HUB-CHAT-002 / ARC-CHAT-002: card parsing and validation; HUB-OPS-003 changes event."""

import json

import httpx
from fastapi.testclient import TestClient

from common.cards import extract_cards, partner_directory
from common.config import load_config
from hearth import ops
from hearth.gateway import create_app
from hearth.store import Store

PARTNERS = partner_directory(load_config())
ORIGIN = "http://127.0.0.1:8080"


def answer(cards_json: str, text: str = "Here are the times.") -> str:
    return f"{text}\n```cards\n{cards_json}\n```"


def test_hub_chat_002_choice_card_parsed_and_block_removed():
    text, cards = extract_cards(answer(json.dumps({"cards": [{"type": "choice", "title": "Pick a time", "options": [
        {"label": "Thu 10 Dec 16:15", "value": "Hold the 16:15 slot"}]}]})), PARTNERS)
    assert text == "Here are the times."
    assert cards == [{"type": "choice", "title": "Pick a time",
                      "options": [{"label": "Thu 10 Dec 16:15", "value": "Hold the 16:15 slot"}]}]


def test_hub_chat_002_confirm_url_must_be_partner_origin():
    good = {"type": "confirm", "partner": "dental", "holdId": "H1", "summary": "Check-up Thu 10 Dec 16:15",
            "priceLabel": "£0.00", "confirmUrl": "http://127.0.0.1:8101/confirm?hold=H1"}
    _, cards = extract_cards(answer(json.dumps({"cards": [good]})), PARTNERS)
    assert cards[0]["partnerName"] == "Harrowmere Family Dental"
    for url in ("http://127.0.0.1:8102/confirm?hold=H1",          # another partner
                "https://evil.example/confirm?hold=H1",
                "http://127.0.0.1:8101.evil.example/x",
                "javascript:alert(1)"):
        _, cards = extract_cards(answer(json.dumps({"cards": [{**good, "confirmUrl": url}]})), PARTNERS)
        assert cards == [], url


def test_hub_chat_002_invalid_cards_dropped():
    raw = {"cards": [
        {"type": "allow", "partner": "dental"},
        {"type": "allow", "partner": "hearth"},                    # the hub isn't a partner
        {"type": "html", "body": "<script>"},
        {"type": "choice", "title": "x", "options": []},
        {"type": "choice", "title": "x", "options": [{"label": "a"}]},
    ]}
    _, cards = extract_cards(answer(json.dumps(raw)), PARTNERS)
    assert cards == [{"type": "allow", "partner": "dental", "partnerName": "Harrowmere Family Dental"}]
    text, cards = extract_cards(answer("{not json"), PARTNERS)
    assert cards == [] and text == "Here are the times."
    assert extract_cards("No cards here.", PARTNERS) == ("No cards here.", [])


def ndjson(*messages) -> bytes:
    return "".join(json.dumps({"response": m}) + "\n" for m in messages).encode()


def test_hub_ops_003_gateway_reports_assistant_writes(tmp_path):
    store = Store(tmp_path / "chat.db")
    ops.load_demo(store, "default")

    def fake_server(request: httpx.Request) -> httpx.Response:
        sly = json.loads(request.content)["sly_data"]
        assert sly["household_id"] == "default" and sly["allowed_partners"] == [] and sly["turn_id"]
        ops.add_timeline_items(store, "default", [{"type": "task", "title": "Consent slip", "date": "2026-12-02"}])
        body = ndjson({"type": "AGENT_FRAMEWORK", "text": answer(json.dumps({"cards": [{"type": "choice", "title": "Anything else?", "options": [{"label": "No", "value": "No thanks"}]}]}), "Added it."), "chat_context": {"x": 1}})
        return httpx.Response(200, content=body, headers={"content-type": "application/json-lines"})

    client = TestClient(create_app(db_path=tmp_path / "chat.db", watch=False, transport=httpx.MockTransport(fake_server)),
                        base_url=ORIGIN)
    response = client.post("/api/chat", json={"text": "add it", "sessionId": "session-1234"}, headers={"Origin": ORIGIN})
    events = [(block.split("\n")[0][7:], json.loads(block.split("\n")[1][6:]))
              for block in response.text.strip().split("\n\n")]
    assert events[0] == ("changes", {"items": [{"undoId": "u1", "label": "Added 1 item"}]})
    assert events[1] == ("answer", {"text": "Added it.", "cards": [
        {"type": "choice", "title": "Anything else?", "options": [{"label": "No", "value": "No thanks"}]}]})


def test_arc_hitl_002_gateway_adds_confirm_and_allow_cards_from_relay(tmp_path):
    """T-403: cards come from what the relay recorded in this turn, not from model text."""
    store = Store(tmp_path / "chat.db")
    ops.load_demo(store, "default")
    real = "ab" * 16

    def fake_server(request: httpx.Request) -> httpx.Response:
        turn = json.loads(request.content)["sly_data"]["turn_id"]
        store.add_watch({"holdId": real, "householdId": "default", "partner": "dental", "turnId": turn,
                         "summary": "Check-up, Child (under 18): Thu 10 Dec 2026 16:15–16:35", "priceLabel": "£0.00",
                         "confirmUrl": f"http://127.0.0.1:8101/confirm?hold={real}", "dateIso": "2026-12-10"})
        ops.append_receipt(store, "default", {"partner": "leisure", "requestText": "swim", "outcome": "refused",
                                              "reason": "not_allowed", "turn": turn})
        ops.append_receipt(store, "default", {"partner": "motors", "requestText": "mot", "outcome": "refused",
                                              "reason": "not_allowed", "turn": "an-older-turn"})
        stale = {"type": "confirm", "partner": "dental", "holdId": "cd" * 16, "summary": "made up",
                 "priceLabel": "£1.00", "confirmUrl": "http://127.0.0.1:8101/confirm?hold=" + "cd" * 16}
        body = ndjson({"type": "AGENT_FRAMEWORK", "text": answer(json.dumps({"cards": [stale]}), "Held it.")})
        return httpx.Response(200, content=body, headers={"content-type": "application/json-lines"})

    client = TestClient(create_app(db_path=tmp_path / "chat.db", watch=False,
                                   transport=httpx.MockTransport(fake_server)), base_url=ORIGIN)
    response = client.post("/api/chat", json={"text": "hold it", "sessionId": "session-1234"}, headers={"Origin": ORIGIN})
    events = [(block.split("\n")[0][7:], json.loads(block.split("\n")[1][6:]))
              for block in response.text.strip().split("\n\n")]
    cards = next(d for e, d in events if e == "answer")["cards"]
    assert cards == [
        {"type": "confirm", "partner": "dental", "holdId": real, "partnerName": "Harrowmere Family Dental",
         "summary": "Check-up, Child (under 18): Thu 10 Dec 2026 16:15–16:35", "priceLabel": "£0.00",
         "confirmUrl": f"http://127.0.0.1:8101/confirm?hold={real}"},
        {"type": "allow", "partner": "leisure", "partnerName": "Harrowmere Leisure"},
    ]


def test_arc_chat_002_tidy_text_drops_bold_markers():
    from common.cards import tidy_text
    assert tidy_text("Held for you: **Tue 8 Dec, £0.00** and __soon__.", []) == "Held for you: Tue 8 Dec, £0.00 and soon."
    assert tidy_text("2 * 3 ** 4 stays", []) == "2 * 3 ** 4 stays"


def test_arc_chat_002_tidy_text_drops_confirm_link_lines_only_with_a_confirm_card():
    from common.cards import tidy_text
    url = "http://127.0.0.1:8101/confirm?hold=H1"
    text = f"Held for 10 minutes.\n\nConfirm on the practice's page: {url}\n\nBook it there."
    card = {"type": "confirm", "confirmUrl": url}
    assert tidy_text(text, [card]) == "Held for 10 minutes.\n\nBook it there."
    assert url in tidy_text(text, [])                     # no card: the link is the only way there


def test_hub_priv_004_allow_card_replaces_ask_me_again_sentences():
    """T-807: with an Allow card the gateway gives one fixed, true sentence about Allow."""
    from common.cards import tidy_text
    allow = {"type": "allow", "partner": "leisure", "partnerName": "Harrowmere Leisure"}
    text = ("Harrowmere Leisure hasn't allowed me to ask them yet. Please tap Allow for Harrowmere Leisure, "
            "then ask me again and I'll check the slots for Wed 9 Dec.\n\n- Plan: pasta on Mon\n- Pocket money allowance: £5")
    tidy = tidy_text(text, [allow])
    assert "ask me again" not in tidy and "hasn't allowed" not in tidy
    assert "- Plan: pasta on Mon" in tidy and "allowance: £5" in tidy                # other lines stay
    assert tidy.endswith("Press Allow below to let Hearth ask Harrowmere Leisure; "
                         "it then carries on with this request by itself.")
    assert tidy_text("Tap Allow, then ask me again.", []) == "Tap Allow, then ask me again."   # no card: untouched


def test_arc_chat_002_markdown_table_becomes_plain_lines():
    """T-804: the chat is plain text, so a table's pipes and rule rows go."""
    from common.cards import tidy_text
    text = ("Priced:\n\n| Item | Price | Allergens |\n|---|---|---|\n| 2 × lentils | £1.20 each | none |\n"
            "|:--|--:|\n| cheddar | £3.25 | milk |\n\nTotal £18.55 | incl. delivery")
    assert tidy_text(text, []) == ("Priced:\n\nItem · Price · Allergens\n2 × lentils · £1.20 each · none\n"
                                   "cheddar · £3.25 · milk\n\nTotal £18.55 | incl. delivery")
