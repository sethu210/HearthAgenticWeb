"""ARC-PARTNER-001, HUB-ACT-007, HUB-PRIV-001/003/004: the partner_call relay, no LLM.

A MockTransport stands in for the harrowmere server and the partner gateway.
"""

import json

import httpx
import pytest

from hearth import ops, relay
from hearth.store import Store
from tests.hearth.conftest import TODAY

HOLD = "0123456789abcdef0123456789abcdef"
OK_REQUEST = "dental check-up for 1 child aged 7, weekdays after 15:30, 1-12 Dec: list free slots"


@pytest.fixture
def db(isolated_hearth_db):
    store = Store(isolated_hearth_db)
    ops.load_demo(store, "default", TODAY)
    return store


class Partner:
    """Fake harrowmere server + partner gateway. Records every request."""

    def __init__(self, answer="Free: Thu 10 Dec 16:15", hold_status="held", fail=None):
        self.answer, self.hold_status, self.fail = answer, hold_status, fail
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail:
            raise self.fail("boom", request=request)
        if request.url.path.endswith("/streaming_chat"):
            line = json.dumps({"response": {"type": "AGENT_FRAMEWORK", "text": self.answer}})
            return httpx.Response(200, text=line + "\n")
        if request.url.path.startswith("/api/holds/"):
            if self.hold_status is None:
                return httpx.Response(404, json={"ok": False, "reason": "hold_unknown"})
            return httpx.Response(200, json={"ok": True, "status": self.hold_status, "dateIso": "2026-12-10",
                                             "summary": "Check-up, Child (under 18): Thu 10 Dec 2026 16:15–16:35",
                                             "priceLabel": "£0.00", "expiresAt": "2026-11-30T08:10:00+00:00"})
        return httpx.Response(404)


def call(db, partner_fake, request=OK_REQUEST, *, partner="dental", allowed=("dental",), turn="turn-1",
         limits=None, **extra):
    sly = {"household_id": "default", "allowed_partners": list(allowed), "turn_id": turn}
    return relay.partner_call(db, "default", sly, "booking", {"partner": partner, "request": request, **extra},
                              transport=httpx.MockTransport(partner_fake), limits=limits or relay.TurnLimits())


def receipt(db):
    return db.load("default")["receipt"]


def test_arc_partner_001_consent_refused_and_receipted(db):
    fake = Partner()
    result = call(db, fake, allowed=())
    assert result["reason"] == "not_allowed" and result["partnerName"] == "Harrowmere Family Dental"
    assert fake.requests == []                                           # nothing was sent
    entry = receipt(db)[-1]
    assert (entry["outcome"], entry["reason"], entry["turn"], entry["requestText"]) == (
        "refused", "not_allowed", "turn-1", OK_REQUEST)


@pytest.mark.parametrize("text, kind", [
    ("check-up for Maya aged 7", "name"),
    ("check-up for maya, aged 7", "name"),
    ("vaccination for Biscuit", "pet_name"),
    ("check-up for a child born 2019", "birth_year"),
    ("home visit to ZZ99 9ZZ", "postcode"),
    ("email me at parent@mail.example", "email"),
    ("call 07700 900123 to confirm", "phone"),
    ("call +44 7700 900123", "phone"),
])
def test_arc_partner_001_pii_filter(db, text, kind):
    fake = Partner()
    result = call(db, fake, text)
    assert (result["reason"], result["kind"]) == ("personal_data", kind)
    assert fake.requests == []
    entry = receipt(db)[-1]
    assert entry["reason"] == f"personal_data:{kind}" and "[removed]" in entry["requestText"]
    for secret in ("Maya", "maya", "Biscuit", "2019", "ZZ99 9ZZ", "parent@mail.example", "07700 900123"):
        assert secret not in entry["requestText"]


@pytest.mark.parametrize("text", [
    OK_REQUEST,
    "hold slotId check_up.2026-12-10.1615.dr_patel, child check-up, expected price 0p",
    'call hold_slot {"slotId": "check_up.2026-12-10.1615.dr_patel", "expectedPriceP": 0}',
    "same time next week for 2 adults, Sat 9am to 12pm",
])
def test_arc_partner_001_pii_filter_allows_ordinary_requests(db, text):
    assert call(db, Partner(), text)["ok"]


def test_arc_partner_001_sends_only_the_request(db):
    fake = Partner()
    result = call(db, fake)
    assert result == {"ok": True, "partner": "dental", "partnerName": "Harrowmere Family Dental",
                      "answer": "Free: Thu 10 Dec 16:15"}
    sent = fake.requests[0]
    assert sent.url == "http://127.0.0.1:8300/api/v1/harrowmere_family_dental/streaming_chat"
    assert json.loads(sent.content) == {"user_message": {"text": OK_REQUEST}}      # no sly_data leaves
    entry = receipt(db)[-1]
    assert (entry["outcome"], entry["responseText"]) == ("ok", "Free: Thu 10 Dec 16:15")


def test_arc_partner_001_limits_per_turn(db):
    limits = relay.TurnLimits()
    assert call(db, Partner(), limits=limits)["ok"]
    assert call(db, Partner(), limits=limits)["reason"] == "already_called"
    assert call(db, Partner(), limits=limits, turn="turn-2")["ok"]                # a new message
    partners = ["leisure", "paws", "littlenest", "motors", "eyecare"]
    results = [call(db, Partner(), partner=p, allowed=partners, limits=limits, turn="turn-3") for p in partners]
    assert [r.get("reason") for r in results] == [None, None, None, None, "call_limit"]
    assert receipt(db)[-1]["reason"] == "call_limit"


def test_arc_partner_001_timeout_is_unknown_and_not_retried(db):
    fake = Partner(fail=httpx.ReadTimeout)
    result = call(db, fake)
    assert (result["reason"], result["outcome"]) == ("timeout", "unknown")
    assert len(fake.requests) == 1
    assert (receipt(db)[-1]["outcome"], receipt(db)[-1]["reason"]) == ("unknown", "timeout")
    assert call(db, Partner(fail=httpx.ConnectError))["reason"] == "partner_unreachable"


def test_hub_act_007_validation(db):
    assert call(db, Partner(), partner="larder")["reason"] == "unknown_partner"          # a shop
    assert call(db, Partner(), "")["reason"] == "bad_request"
    assert call(db, Partner(), "x" * 141)["reason"] == "bad_request"
    assert call(db, Partner(), recordId="c99")["reason"] == "unknown_record"
    assert receipt(db) == []                                             # invalid calls aren't partner calls


def test_arc_hitl_001_hold_verified_with_partner_and_watched(db):
    fake = Partner(answer=f"Held. holdId {HOLD}, confirm at http://evil.example/confirm?hold={HOLD}")
    result = call(db, fake, f"hold slotId check_up.2026-12-10.1615.dr_patel", recordId="c1")
    assert result["hold"] == {"holdId": HOLD, "summary": "Check-up, Child (under 18): Thu 10 Dec 2026 16:15–16:35",
                              "priceLabel": "£0.00", "confirmUrl": f"http://127.0.0.1:8101/confirm?hold={HOLD}",
                              "dateIso": "2026-12-10", "expiresAt": "2026-11-30T08:10:00+00:00"}
    assert fake.requests[1].url == f"http://127.0.0.1:8101/api/holds/{HOLD}"       # the partner's own route
    watch = db.watches("default")[0]
    assert (watch["hold_id"], watch["turn_id"], watch["record_id"], watch["status"]) == (HOLD, "turn-1", "c1", "held")
    assert receipt(db)[-1]["holdId"] == HOLD


@pytest.mark.parametrize("status", ["expired", "confirmed", None])
def test_arc_hitl_001_unverified_hold_ignored(db, status):
    result = call(db, Partner(answer=f"Held: {HOLD}", hold_status=status))
    assert result["ok"] and "hold" not in result and db.watches("default") == []


def test_hub_priv_001_receipt_keeps_last_200(db):
    for i in range(205):
        ops.append_receipt(db, "default", {"partner": "dental", "requestText": f"r{i}", "outcome": "ok"})
    entries = receipt(db)
    assert len(entries) == 200 and entries[0]["requestText"] == "r5"


def test_hub_priv_004_allowed_partners(db):
    assert ops.set_partner_allowed(db, "default", "dental", True)["allowedPartners"] == ["dental"]
    assert ops.set_partner_allowed(db, "default", "dental", True)["allowedPartners"] == ["dental"]
    assert ops.allowed_partners(db, "default") == ["dental"]
    assert ops.set_partner_allowed(db, "default", "dental", False)["allowedPartners"] == []
    assert ops.set_partner_allowed(db, "default", "nowhere", True)["reason"] == "unknown_partner"
    assert ops.set_partner_allowed(db, "default", "dental", "yes")["reason"] == "not_boolean"
    assert db.load("default")["undo"] == []                               # a consent switch, not undoable
