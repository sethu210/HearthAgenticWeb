"""The partner_call relay (ARC-PARTNER-001, HUB-ACT-007, HUB-PRIV-001/004).

Hearth reaches a Harrowmere business only through here. In order, it checks:
  1. the partner and request are valid (enum from config, 1-140 characters);
  2. consent: the partner is in sly_data["allowed_partners"] (set by the gateway from Settings);
  3. the personal-data filter: no household first name, pet name, birth year, postcode,
     email address or phone number;
  4. limits: one call per partner and four calls per chat turn.
Then it sends the request text, and nothing else (no sly_data), to the partner's network.
A timeout (60 s) is "unknown" and never retried. Every call or refusal is written to the
privacy receipt. If the answer names a hold, the relay checks it with the partner's own
status route (so the hold's facts come from the partner, not from model text) and records
it for the gateway's hold watcher (ARC-HITL-003).
"""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Any

import httpx

from common.config import get_site, load_config, server_url, site_origin
from hearth import ops
from hearth.store import Store

MAX_REQUEST = 140
CALLS_PER_TURN = 4
CALL_TIMEOUT_S = 60.0
STATUS_TIMEOUT_S = 10.0
MAX_ANSWER = 3000
FINAL_TYPE = "AGENT_FRAMEWORK"

HOLD_ID = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", re.I)
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
CONFIRM_PATH = re.compile(r"(/[a-z]{1,20})?/confirm")
PHONE = re.compile(r"(?<![\d.])(?:\+44\s?|0)\d(?:[\s-]?\d){8,10}(?![\d.])")


class TurnLimits:
    """Calls per chat turn (in memory, in the neuro-san server process). Old turns are pruned."""

    def __init__(self, ttl_s: float = 3600, max_turns: int = 1000) -> None:
        self.ttl_s, self.max_turns = ttl_s, max_turns
        self.turns: dict[str, tuple[float, list[str]]] = {}
        self.lock = threading.Lock()

    def claim(self, turn_id: str, partner: str) -> str | None:
        """Record a call; returns a refusal reason if it's over a limit."""
        with self.lock:
            now = time.monotonic()
            for key in [k for k, (at, _) in self.turns.items() if now - at > self.ttl_s]:
                del self.turns[key]
            while len(self.turns) >= self.max_turns:
                del self.turns[next(iter(self.turns))]
            at, calls = self.turns.get(turn_id, (now, []))
            if partner in calls:
                return "already_called"
            if len(calls) >= CALLS_PER_TURN:
                return "call_limit"
            self.turns[turn_id] = (at, calls + [partner])
            return None


LIMITS = TurnLimits()


def personal_data(doc: dict, text: str) -> tuple[str | None, str]:
    """(kind of personal data found or None, the text with it removed) for the receipt."""
    found: str | None = None
    redacted = text
    words = [(m["firstName"], "name") for m in doc.get("members", [])] + \
            [(p["name"], "pet_name") for p in doc.get("pets", [])]
    for word, kind in words:
        pattern = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.I)
        if word and pattern.search(redacted):
            found = found or kind
            redacted = pattern.sub("[removed]", redacted)
    for year in {str(m["birthYear"]) for m in doc.get("members", []) if m.get("birthYear")}:
        pattern = re.compile(rf"(?<!\d){year}(?!\d)")
        if pattern.search(redacted):
            found = found or "birth_year"
            redacted = pattern.sub("[removed]", redacted)
    for pattern, kind in ((EMAIL, "email"), (POSTCODE, "postcode"), (PHONE, "phone")):
        if pattern.search(redacted):
            found = found or kind
            redacted = pattern.sub("[removed]", redacted)
    return found, redacted


def _final_text(body: str) -> str | None:
    answer = None
    for line in body.splitlines():
        try:
            message = json.loads(line).get("response") or {}
        except (json.JSONDecodeError, AttributeError):
            continue
        if message.get("type") == FINAL_TYPE:
            answer = message.get("text") or ""
    return answer


def partner_call(store: Store, household_id: str, sly_data: dict, kind: str, args: dict, *,
                 transport: httpx.BaseTransport | None = None, limits: TurnLimits = LIMITS,
                 config: dict | None = None) -> dict[str, Any]:
    """HUB-ACT-007. Returns {ok, partner, partnerName, answer, hold?} or {ok:false, reason, ...}."""
    config = config or load_config()
    partner, request, record_id = args.get("partner"), args.get("request"), args.get("recordId")
    if partner not in ops.partner_ids(kind):
        return {"ok": False, "reason": "unknown_partner", "field": "partner", "allowed": ops.partner_ids(kind)}
    if not isinstance(request, str) or not 1 <= len(request.strip()) <= MAX_REQUEST:
        return {"ok": False, "reason": "bad_request", "field": "request", "max": MAX_REQUEST}
    request = " ".join(request.split())
    doc = store.load(household_id) or {}
    if record_id is not None and not any(c["id"] == record_id for c in doc.get("checkups", [])):
        return {"ok": False, "reason": "unknown_record", "field": "recordId"}
    name = ops.partner_name(partner)
    turn = sly_data.get("turn_id") if isinstance(sly_data.get("turn_id"), str) else None

    def receipt(outcome: str, reason: str | None = None, text: str = request, **extra: Any) -> None:
        ops.append_receipt(store, household_id, {"partner": partner, "partnerName": name, "requestText": text,
                                                 "outcome": outcome, "reason": reason, "turn": turn, **extra})

    allowed = sly_data.get("allowed_partners") or []
    if partner not in allowed:                                          # consent (HUB-PRIV-004)
        receipt("refused", "not_allowed")
        return {"ok": False, "reason": "not_allowed", "partner": partner, "partnerName": name,
                "detail": f"The parent hasn't allowed Hearth to ask {name}. Hearth shows them an Allow "
                          "button; tell them to press it and ask again."}
    kind_found, redacted = personal_data(doc, request)
    if kind_found:                                                      # PII filter
        receipt("refused", f"personal_data:{kind_found}", text=redacted)
        return {"ok": False, "reason": "personal_data", "kind": kind_found,
                "detail": "Rewrite the request with no names, birth years, postcodes, emails or phone "
                          "numbers (say '1 child aged 7'), then call again."}
    over = limits.claim(turn or f"no-turn-{time.monotonic_ns()}", partner)
    if over:                                                            # limits
        receipt("refused", over)
        return {"ok": False, "reason": over,
                "detail": "Only one request per business and four in all for each message. "
                          "Answer with what you have."}

    site = get_site(config, partner)
    url = f"{server_url(config, site['server'])}/api/v1/{site['network']}/streaming_chat"
    try:
        with httpx.Client(timeout=CALL_TIMEOUT_S, transport=transport) as http:
            response = http.post(url, json={"user_message": {"text": request}})   # no sly_data leaves
    except httpx.TimeoutException:
        receipt("unknown", "timeout")
        return {"ok": False, "reason": "timeout", "outcome": "unknown",
                "detail": f"{name} didn't answer in time. Don't retry: tell the parent it's not known "
                          "whether anything happened, and suggest checking the business's page."}
    except httpx.HTTPError:
        receipt("unknown", "partner_unreachable")
        return {"ok": False, "reason": "partner_unreachable", "outcome": "unknown",
                "detail": f"{name} can't be reached right now. Don't retry."}
    answer = _final_text(response.text) if response.status_code == 200 else None
    if answer is None:
        receipt("unknown", f"partner_error_{response.status_code}")
        return {"ok": False, "reason": "partner_error", "outcome": "unknown"}
    answer = answer[:MAX_ANSWER]

    result: dict[str, Any] = {"ok": True, "partner": partner, "partnerName": name, "answer": answer}
    hold = _verified_hold(config, site, answer, transport)
    if hold:
        result["hold"] = hold
        store.add_watch({**hold, "householdId": household_id, "partner": partner, "recordId": record_id,
                         "turnId": turn})
    receipt("ok", text=request, responseText=answer[:300], holdId=(hold or {}).get("holdId"))
    return result


def _verified_hold(config: dict, site: dict, answer: str, transport) -> dict[str, Any] | None:
    """The first hold id in the answer that the partner confirms is held (ARC-HITL-001)."""
    origin = site_origin(config, site)
    for hold_id in HOLD_ID.findall(answer)[:2]:
        try:
            with httpx.Client(timeout=STATUS_TIMEOUT_S, transport=transport) as http:
                response = http.get(f"{origin}/api/holds/{hold_id}")
            status = response.json()
        except (httpx.HTTPError, ValueError):
            continue
        if response.status_code == 200 and status.get("status") == "held":
            # A booking+shop site (Paws) serves its shop's confirm page at /shop/confirm. Only
            # the path comes from the partner; the origin is always Hearth's config.
            path = status.get("confirmPath")
            path = path if isinstance(path, str) and CONFIRM_PATH.fullmatch(path) else "/confirm"
            return {"holdId": hold_id, "summary": status["summary"], "priceLabel": status["priceLabel"],
                    "confirmUrl": f"{origin}{path}?hold={hold_id}", "dateIso": status.get("dateIso"),
                    "expiresAt": status.get("expiresAt")}
    return None
