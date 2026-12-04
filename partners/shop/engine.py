"""Shop engine (SHP-OPS-001..003, SHP-ACT, ARC-HITL-001).

One set of functions behind both the shop's REST routes (the page) and its coded tools
(the agent), so they always agree (PLT-ACT-001). Every function takes `now`
(timezone-aware) so tests are exact; callers pass None for the clock.

Delivery slot ids are readable: <YYYY-MM-DD>.<HHMM> (the slot's start).
A priced basket the agent may hold gets a short basketId ("Q" + 6 digits), so a hold
request fits in Hearth's 140-character partner request (T-500).
"""

from __future__ import annotations

import random
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Any

from common.dates import (WEEKDAYS, is_iso_date, label, london_datetime, minutes, money_label, parse_date,
                          to_london, today_london)
from partners.shop.site import ALLERGENS, TAGS
from partners.shop.store import ShopStore, ShopTx, iso

HOLD_MINUTES = 10
QUOTE_MINUTES = 60
QUOTE_SLOTS = 4                   # delivery slots returned with a holdable quote
MAX_TERMS = 12
DEFAULT_MAX = 30
HOLD_ID = re.compile(r"^[0-9a-f]{32}$")
BASKET_ID = re.compile(r"^Q\d{6}$")
SLOT_ID = re.compile(r"^(\d{4}-\d{2}-\d{2})\.(\d{2})(\d{2})$")
POSTCODE = re.compile(r"^([A-Z]{1,2}\d[A-Z\d]?)\s*(\d[A-Z]{2})$")
PHONE_PUNCT = re.compile(r"[\s()+\-]")
WORD = re.compile(r"[a-z0-9]+")
STOP = {"a", "an", "and", "the", "of", "in", "for", "with", "pack", "x", "g", "kg", "ml", "litre", "litres"}

Result = dict[str, Any]


def refusal(reason: str, field: str | None = None, **extra: Any) -> Result:
    result: Result = {"ok": False, "reason": reason}
    if field:
        result["field"] = field
    result.update(extra)
    return result


def _clock(now: datetime | None) -> datetime:
    return now or datetime.now(timezone.utc)


def allergen_label(allergen: str) -> str:
    return allergen.replace("_", " ")


def _category_labels(site: dict) -> dict[str, str]:
    return {c["id"]: c["label"] for c in site["categories"]}


def sells_food(site: dict) -> bool:
    """A shop whose products carry dietary tags or allergens. Others (Outfitters) hide that UI."""
    return any(p["tags"] or p["allergens"] or p["mayContain"] for p in site["products"])


def _product(site: dict, product_id: Any) -> dict | None:
    return next((p for p in site["products"] if p["id"] == product_id), None)


# --- get_info ---------------------------------------------------------------------------

def get_info(site: dict, now: datetime | None = None) -> Result:
    """SHP-ACT-001: categories, delivery fee, free-over threshold, minimum, policies, today."""
    today = today_london(_clock(now))
    d = site["delivery"]
    counts = {c["id"]: 0 for c in site["categories"]}
    for product in site["products"]:
        counts[product["category"]] += 1
    gift = site["options"]["giftWrapP"]
    result: Result = {
        "ok": True, "name": site["name"], "tagline": site["tagline"], "businessKind": site["businessKind"],
        "todayIso": today.isoformat(), "todayLabel": label(today),
        "address": site["address"], "phone": site["phone"], "email": site["email"],
        "pageUrl": site["_reg"]["origin"] + "/",
        "categories": [{**c, "products": counts[c["id"]]} for c in site["categories"]],
        "delivery": {"feeP": d["feeP"], "feeLabel": money_label(d["feeP"]),
                     "freeOverP": d["freeOverP"], "freeOverLabel": money_label(d["freeOverP"]),
                     "minOrderP": d["minOrderP"], "minOrderLabel": money_label(d["minOrderP"]),
                     "slots": d["slots"], "aheadDays": d["aheadDays"], "sameDayCutoff": d["sameDayCutoff"]},
        "giftWrap": None if gift is None else {"priceP": gift, "priceLabel": money_label(gift)},
        "food": sells_food(site),
        "allergens": [{"id": a, "label": allergen_label(a)} for a in ALLERGENS],
        "tags": list(TAGS),
        "policies": site["policies"],
        "rules": {**site["rules"], "holdMinutes": HOLD_MINUTES},
        "cannotDo": site["cannotDo"],
    }
    if site.get("demoNote"):
        result["demoNote"] = site["demoNote"]
    return result


# --- stock --------------------------------------------------------------------------------

def _used(tx: ShopTx) -> tuple[dict[tuple[str, str], int], dict[str, int]]:
    """Units taken per (productId, variantId) and places taken per delivery slot."""
    stock: dict[tuple[str, str], int] = {}
    places: dict[str, int] = {}
    for basket, slot_id in tx.taken():
        places[slot_id] = places.get(slot_id, 0) + 1
        for line in basket["lines"]:
            key = (line["productId"], line.get("variantId") or "")
            stock[key] = stock.get(key, 0) + line["qty"]
    return stock, places


def _available(product: dict, variant: dict | None, used: dict) -> int:
    base = variant["stock"] if variant else product["stock"]
    return max(0, base - used.get((product["id"], variant["id"] if variant else ""), 0))


def _public(site: dict, product: dict, used: dict) -> Result:
    out: Result = {"productId": product["id"], "name": product["name"], "category": product["category"],
                   "priceP": product["priceP"], "priceLabel": money_label(product["priceP"]),
                   "unit": product["unit"], "tags": product["tags"], "allergens": product["allergens"],
                   "mayContain": product["mayContain"]}
    if product["variants"]:
        variants = [{"variantId": v["id"], "label": v["label"], "available": _available(product, v, used)}
                    for v in product["variants"]]
        for v in variants:
            v["inStock"] = v["available"] > 0
        out["variants"] = variants
        out["available"] = sum(v["available"] for v in variants)
    else:
        out["available"] = _available(product, None, used)
    out["inStock"] = out["available"] > 0
    return out


# --- search ---------------------------------------------------------------------------------

def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("oes"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _tokens(text: str) -> list[str]:
    return [_stem(w) for w in WORD.findall(text.casefold()) if w not in STOP and not w.isdigit()]


def _score(site: dict, product: dict, term_tokens: list[str]) -> tuple[int, int]:
    """(match score, name length) for one search term: name words count double."""
    name = set(_tokens(product["name"]))
    other = set(_tokens(" ".join(product.get("keywords", []) + [product["id"].replace("_", " ")])))
    other |= set(_tokens(_category_labels(site)[product["category"]]))
    score = sum(2 if t in name else 1 if t in other else 0 for t in term_tokens)
    return score, len(name)


def _passes(product: dict, category, tags: set[str], free_from: set[str]) -> list[str]:
    """Why a product is filtered out: the allergens it contains or may contain, or 'filters'."""
    if category and product["category"] != category:
        return ["filters"]
    if not tags <= set(product["tags"]):
        return ["filters"]
    return sorted(free_from & (set(product["allergens"]) | set(product["mayContain"])))


def _search_args(site: dict, args: dict) -> tuple[Result | None, dict]:
    terms = args.get("terms")
    if terms is not None:
        if not isinstance(terms, list) or len(terms) > MAX_TERMS or \
                not all(isinstance(t, str) and 1 <= len(t.strip()) <= 40 for t in terms):
            return refusal("bad_terms", "terms", max=MAX_TERMS, maxLength=40), {}
    category = args.get("category")
    if category is not None and category not in _category_labels(site):
        return refusal("unknown_category", "category", allowed=list(_category_labels(site))), {}
    tags = args.get("tags") or []
    if not isinstance(tags, list) or not set(tags) <= set(TAGS):
        return refusal("bad_tags", "tags", allowed=list(TAGS)), {}
    free_from = args.get("freeFrom") or []
    if not isinstance(free_from, list) or not set(free_from) <= set(ALLERGENS):
        return refusal("unknown_allergen", "freeFrom", allowed=list(ALLERGENS)), {}
    query = args.get("query")
    if query is not None and not (isinstance(query, str) and len(query.strip()) <= 40):
        return refusal("bad_terms", "query", maxLength=40), {}
    limit = args.get("max")
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200):
        return refusal("bad_max", "max", min=1, max=200), {}
    return None, {"terms": [t.strip() for t in terms or []], "query": (query or "").strip(), "category": category, "tags": set(tags),
                  "freeFrom": set(free_from), "max": limit}


def search(site: dict, store: ShopStore, args: dict, now: datetime | None = None) -> Result:
    """SHP-ACT-002 / REST /api/search.

    With `terms` (the agent): the best match per term that passes the filters; `unmatched`
    terms; and `filteredOut`, the best match a filter removed (so the agent can say "the
    granola may contain peanuts" and offer the substitute). With no terms (the page): the
    catalogue, filtered, and with `query` only the products matching it, best first."""
    now = _clock(now)
    problem, a = _search_args(site, args if isinstance(args, dict) else {})
    if problem:
        return problem
    with store.tx(now) as tx:
        used, _ = _used(tx)
    if not a["terms"]:
        products = [p for p in site["products"] if not _passes(p, a["category"], a["tags"], a["freeFrom"])]
        if a["query"]:
            tokens = _tokens(a["query"])
            scored = [(p, _score(site, p, tokens)) for p in products]
            products = [p for p, s in sorted(scored, key=lambda item: -item[1][0]) if s[0] > 0]
        found = [_public(site, p, used) for p in products]
        limit = a["max"] or 200
        return {"ok": True, "products": found[:limit], "count": len(found), "more": len(found) > limit}

    results, unmatched, filtered = [], [], []
    for term in a["terms"][:a["max"] or DEFAULT_MAX]:
        tokens = _tokens(term)
        scored = [(p, _score(site, p, tokens)) for p in site["products"]] if tokens else []
        scored = [(p, s) for p, s in scored if s[0] > 0]
        # Best first: higher score, in stock, then the shorter (more specific) name, then catalogue order.
        scored.sort(key=lambda item: (-item[1][0], _available(item[0], None, used) == 0 and not item[0]["variants"],
                                      item[1][1]))
        allowed = [p for p, _ in scored if not _passes(p, a["category"], a["tags"], a["freeFrom"])]
        if allowed:
            results.append({"term": term, **_public(site, allowed[0], used)})
        else:
            unmatched.append(term)
        if scored and scored[0][0] not in allowed:
            best = scored[0][0]
            why = _passes(best, a["category"], a["tags"], a["freeFrom"])
            filtered.append({"term": term, "productId": best["id"], "name": best["name"],
                             "allergens": best["allergens"], "mayContain": best["mayContain"],
                             "because": why})
    return {"ok": True, "results": results, "unmatched": unmatched, "filteredOut": filtered}


# --- delivery slots ------------------------------------------------------------------------

def _seed_taken(site: dict, slot_id: str, capacity: int) -> int:
    rng = random.Random(f"{site['id']}|delivery|{slot_id}")
    rate = site.get("seedBusyRate", 0)
    return sum(1 for _ in range(capacity) if rng.random() < rate)


def _slot_for(site: dict, day: date, start: str) -> dict | None:
    return next((s for s in site["delivery"]["slots"]
                 if s["weekday"] == WEEKDAYS[day.weekday()] and s["start"] == start), None)


def _slot(site: dict, day: date, item: dict, places: dict[str, int]) -> Result:
    slot_id = f"{day.isoformat()}.{item['start'].replace(':', '')}"
    left = item["capacity"] - _seed_taken(site, slot_id, item["capacity"]) - places.get(slot_id, 0)
    return {"slotId": slot_id, "dateIso": day.isoformat(), "dateLabel": label(day), "start": item["start"],
            "end": item["end"], "available": max(0, left)}


def _horizon(site: dict, now: datetime) -> tuple[date, date]:
    today = today_london(now)
    return today, today + timedelta(days=site["delivery"]["aheadDays"] - 1)


def _orderable(site: dict, day: date, start: str, now: datetime) -> str | None:
    """None if a slot can still be ordered now, else the refusal reason."""
    today, last = _horizon(site, now)
    if day < today or london_datetime(day, start) <= now:
        return "slot_past"
    if day > last:
        return "slot_out_of_range"
    local = to_london(now)
    if day == today and local.hour * 60 + local.minute >= minutes(site["delivery"]["sameDayCutoff"]):
        return "same_day_closed"
    return None


def delivery_slots(site: dict, store: ShopStore, args: dict | None = None, now: datetime | None = None) -> Result:
    """SHP-ACT-003 / REST /api/delivery-slots: free slots over the next aheadDays days."""
    now = _clock(now)
    args = args if isinstance(args, dict) else {}
    today, last = _horizon(site, now)
    start = today
    if args.get("fromDate") is not None:
        if not is_iso_date(args["fromDate"]):
            return refusal("bad_date", "fromDate", format="YYYY-MM-DD")
        start = max(today, parse_date(args["fromDate"]))
        if start > last:
            return refusal("slot_out_of_range", "fromDate", lastIso=last.isoformat())
    with store.tx(now) as tx:
        _, places = _used(tx)
    slots = []
    day = start
    while day <= last:
        for item in site["delivery"]["slots"]:
            if item["weekday"] != WEEKDAYS[day.weekday()] or _orderable(site, day, item["start"], now):
                continue
            slot = _slot(site, day, item, places)
            if slot["available"] > 0:
                slots.append(slot)
        day += timedelta(days=1)
    slots.sort(key=lambda s: (s["dateIso"], s["start"]))
    return {"ok": True, "todayIso": today.isoformat(), "lastIso": last.isoformat(), "slots": slots}


def _check_slot(site: dict, slot_id: Any, places: dict[str, int], now: datetime) -> tuple[Result | None, Result | None]:
    match = SLOT_ID.match(slot_id) if isinstance(slot_id, str) else None
    if not match or not is_iso_date(match.group(1)):
        return None, refusal("slot_unknown", "slotId")
    day, start = parse_date(match.group(1)), f"{match.group(2)}:{match.group(3)}"
    reason = _orderable(site, day, start, now)          # past or too far ahead says so, whatever the time
    if reason:
        return None, refusal(reason, "slotId", sameDayCutoff=site["delivery"]["sameDayCutoff"])
    item = _slot_for(site, day, start)
    if item is None:
        return None, refusal("slot_unknown", "slotId")
    slot = _slot(site, day, item, places)
    if slot["available"] <= 0:
        return None, refusal("slot_full", "slotId")
    slot.pop("available")
    return slot, None


# --- pricing ----------------------------------------------------------------------------

def _line(site: dict, raw: Any, used: dict, index: int) -> tuple[Result | None, Result | None]:
    """One basket line priced, or a refusal for it (SHP-OPS-002)."""
    if not isinstance(raw, dict):
        return None, refusal("bad_lines", "lines", index=index)
    product = _product(site, raw.get("productId"))
    if product is None:
        return None, refusal("unknown_product", "lines", index=index, productId=raw.get("productId"))
    qty = raw.get("qty", 1)
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        return None, refusal("bad_qty", "lines", index=index, productId=product["id"])
    if qty > site["rules"]["maxQtyPerLine"]:
        return None, refusal("qty_over_limit", "lines", index=index, productId=product["id"],
                             max=site["rules"]["maxQtyPerLine"])
    variant = None
    if product["variants"]:
        variant = next((v for v in product["variants"] if v["id"] == raw.get("variantId")), None)
        if variant is None:
            return None, refusal("unknown_variant", "lines", index=index, productId=product["id"],
                                 allowed=[v["id"] for v in product["variants"]])
    elif raw.get("variantId") is not None:
        return None, refusal("unknown_variant", "lines", index=index, productId=product["id"], allowed=[])
    available = _available(product, variant, used)
    if available == 0:
        return None, refusal("out_of_stock", "lines", index=index, productId=product["id"], name=product["name"])
    if qty > available:
        return None, refusal("not_enough_stock", "lines", index=index, productId=product["id"],
                             name=product["name"], available=available)
    line: Result = {"productId": product["id"], "name": product["name"], "qty": qty,
                    "unitPriceP": product["priceP"], "unitPriceLabel": money_label(product["priceP"]),
                    "lineP": product["priceP"] * qty, "lineLabel": money_label(product["priceP"] * qty),
                    "unit": product["unit"], "allergens": product["allergens"], "mayContain": product["mayContain"],
                    "tags": product["tags"]}
    if variant:
        line.update({"variantId": variant["id"], "variantLabel": variant["label"]})
    return line, None


def _merge(lines: list) -> list:
    """Same product and variant twice becomes one line (quantities added)."""
    merged: dict[tuple, dict] = {}
    out = []
    for raw in lines:
        if not isinstance(raw, dict):
            out.append(raw)
            continue
        key = (raw.get("productId"), raw.get("variantId"))
        if key in merged and isinstance(merged[key].get("qty", 1), int) and isinstance(raw.get("qty", 1), int):
            merged[key]["qty"] = merged[key].get("qty", 1) + raw.get("qty", 1)
            continue
        merged[key] = {**raw}
        out.append(merged[key])
    return out


def _totals(site: dict, subtotal: int, gift_wrap: bool) -> Result:
    """SHP-OPS-003: subtotal + delivery (0 at or over freeOverP) + gift wrap."""
    d = site["delivery"]
    delivery = 0 if subtotal >= d["freeOverP"] else d["feeP"]
    wrap = site["options"]["giftWrapP"] if gift_wrap else 0
    total = subtotal + delivery + wrap
    out: Result = {"subtotalP": subtotal, "deliveryP": delivery, "totalP": total,
                   "labels": {"subtotal": money_label(subtotal),
                              "delivery": "Free" if delivery == 0 else money_label(delivery),
                              "total": money_label(total)},
                   "belowMinimum": subtotal < d["minOrderP"], "minOrderP": d["minOrderP"],
                   "minOrderLabel": money_label(d["minOrderP"])}
    if subtotal < d["freeOverP"]:
        out["toFreeDeliveryP"] = d["freeOverP"] - subtotal
        out["labels"]["toFreeDelivery"] = money_label(d["freeOverP"] - subtotal)
    if gift_wrap:
        out["giftWrapP"] = wrap
        out["labels"]["giftWrap"] = money_label(wrap)
    return out


def _price(site: dict, tx: ShopTx, lines: Any, gift_wrap: Any) -> tuple[Result, list[Result], list[Result]]:
    """(totals or a whole-basket refusal, priced lines, line refusals)."""
    if not isinstance(lines, list) or not lines:
        return refusal("bad_lines", "lines"), [], []
    lines = _merge(lines)
    if len(lines) > site["rules"]["maxLines"]:
        return refusal("too_many_lines", "lines", max=site["rules"]["maxLines"]), [], []
    if gift_wrap is not None and not isinstance(gift_wrap, bool):
        return refusal("bad_gift_wrap", "giftWrap"), [], []
    if gift_wrap and site["options"]["giftWrapP"] is None:
        return refusal("gift_wrap_not_offered", "giftWrap"), [], []
    used, _ = _used(tx)
    priced, refused = [], []
    for index, raw in enumerate(lines):
        line, problem = _line(site, raw, used, index)
        if problem:
            refused.append(problem)
        else:
            priced.append(line)
    return {"ok": True, **_totals(site, sum(line["lineP"] for line in priced), bool(gift_wrap))}, priced, refused


def _new_basket_id(tx: ShopTx) -> str:
    for _ in range(200):
        basket_id = f"Q{secrets.randbelow(900000) + 100000}"
        if not tx.quote_exists(basket_id):
            return basket_id
    raise RuntimeError("no free basket id")


def price_lines(site: dict, store: ShopStore, args: dict, now: datetime | None = None, *,
                quote: bool = False) -> Result:
    """SHP-ACT-008 price_basket / REST /api/price. Refused lines are listed, not fatal.

    With quote=True (the agent's tool) a basket with no refusals that meets the minimum
    gets a basketId, valid for QUOTE_MINUTES, which hold_basket accepts instead of lines."""
    now = _clock(now)
    args = args if isinstance(args, dict) else {}
    with store.tx(now) as tx:
        totals, priced, refused = _price(site, tx, args.get("lines"), args.get("giftWrap"))
        if not totals["ok"]:
            return totals
        result = {**totals, "lines": priced, "refusals": refused}
        if quote and priced and not refused and not totals["belowMinimum"]:
            basket_id = _new_basket_id(tx)
            tx.insert_quote(basket_id, [{k: line[k] for k in ("productId", "variantId", "qty") if k in line}
                                        for line in priced], bool(args.get("giftWrap")),
                            iso(now + timedelta(minutes=QUOTE_MINUTES)))
            result["basketId"] = basket_id
    if "basketId" in result:                    # holdable: offer slots in the same answer (T-008)
        slots = delivery_slots(site, store, {}, now).get("slots", [])[:QUOTE_SLOTS]
        result["deliverySlots"] = [{k: s[k] for k in ("slotId", "dateLabel", "start", "end") if k in s}
                                   for s in slots]
    return result


def _basket_summary(site: dict, basket: Result, slot: Result) -> str:
    items = sum(line["qty"] for line in basket["lines"])
    lines = len(basket["lines"])
    head = f"{items} item{'s' if items != 1 else ''}"
    if lines != items:
        head += f" ({lines} products)"
    return f"Groceries, {head}: delivery {slot['dateLabel']} {slot['start']}–{slot['end']}" \
        if site["businessKind"] == "grocer" else \
        f"Order, {head}: delivery {slot['dateLabel']} {slot['start']}–{slot['end']}"


def _basket(site: dict, tx: ShopTx, lines: Any, gift_wrap: Any, slot_id: Any, expected: Any,
            now: datetime) -> tuple[Result | None, Result | None, Result | None]:
    """(basket, slot, refusal) for a hold or an order. SHP-OPS-002 in a fixed order."""
    totals, priced, refused = _price(site, tx, lines, gift_wrap)
    if not totals["ok"]:
        return None, None, totals
    if refused:
        return None, None, refused[0]
    if totals["belowMinimum"]:
        return None, None, refusal("below_minimum", "lines", minOrderP=totals["minOrderP"],
                                   minOrderLabel=totals["minOrderLabel"], subtotalP=totals["subtotalP"])
    _, places = _used(tx)
    slot, problem = _check_slot(site, slot_id, places, now)
    if problem:
        return None, None, problem
    if isinstance(expected, bool) or not isinstance(expected, int):
        return None, None, refusal("bad_total", "expectedTotalP")
    if expected != totals["totalP"]:                                      # PLT-ACT-006
        return None, None, refusal("total_changed", "expectedTotalP", totalP=totals["totalP"],
                                   totalLabel=totals["labels"]["total"])
    basket = {**totals, "lines": priced, "giftWrap": bool(gift_wrap)}
    basket.pop("ok")
    return basket, slot, None


def hold_basket(site: dict, store: ShopStore, args: dict, now: datetime | None = None) -> Result:
    """SHP-ACT-009 / ARC-HITL-001: a 10-minute hold on exact lines and a slot, no personal data."""
    now = _clock(now)
    args = args if isinstance(args, dict) else {}
    with store.tx(now) as tx:
        lines, gift_wrap = args.get("lines"), args.get("giftWrap")
        if args.get("basketId") is not None:
            basket_id = args["basketId"]
            quote = tx.quote(basket_id) if isinstance(basket_id, str) and BASKET_ID.match(basket_id) else None
            if quote is None:
                return refusal("basket_unknown", "basketId")
            lines = quote["lines"]
            gift_wrap = quote["giftWrap"] if gift_wrap is None else gift_wrap
        basket, slot, problem = _basket(site, tx, lines, gift_wrap, args.get("slotId"), args.get("expectedTotalP"), now)
        if problem:
            return problem
        summary = _basket_summary(site, basket, slot)
        basket["summary"] = summary
        expires = now + timedelta(minutes=HOLD_MINUTES)
        hold_id = secrets.token_hex(16)                                   # 128-bit
        tx.insert_hold(hold_id, basket, slot, iso(expires))
    total = basket["labels"]["total"]
    return {"ok": True, "holdId": hold_id, "summary": summary, "totalP": basket["totalP"], "totalLabel": total,
            "priceLabel": total, "confirmUrl": f"{site['_reg']['origin']}{site['_reg'].get('shopPath', '')}/confirm?hold={hold_id}",
            "expiresAt": iso(expires),
            "expiresLabel": f"Held until {to_london(expires).strftime('%H:%M')} ({HOLD_MINUTES} minutes)"}


# --- checkout -----------------------------------------------------------------------------

def normal_postcode(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    match = POSTCODE.match(" ".join(value.upper().split()))
    return f"{match.group(1)} {match.group(2)}" if match else None


def _details(args: dict) -> tuple[Result | None, Result | None]:
    """Name 1-60, address line 1-100, UK-shaped postcode, phone 10-13 digits if given, notes <= 200."""
    name = args.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
        return None, refusal("bad_name", "name", max=60)
    address = args.get("address")
    if not isinstance(address, str) or not 1 <= len(address.strip()) <= 100:
        return None, refusal("bad_address", "address", max=100)
    postcode = normal_postcode(args.get("postcode"))
    if postcode is None:
        return None, refusal("bad_postcode", "postcode")
    phone = args.get("phone") or ""
    if not isinstance(phone, str):
        return None, refusal("bad_phone", "phone")
    digits = PHONE_PUNCT.sub("", phone)
    if phone.strip() and (not digits.isdigit() or not 10 <= len(digits) <= 13):
        return None, refusal("bad_phone", "phone", minDigits=10, maxDigits=13)
    notes = args.get("notes") or ""
    if not isinstance(notes, str) or len(notes) > 200:
        return None, refusal("notes_too_long", "notes", max=200)
    return {"name": " ".join(name.split()), "address": " ".join(address.split()), "postcode": postcode,
            "phone": phone.strip(), "notes": notes.strip()}, None


def _new_ref(site: dict, tx: ShopTx) -> str:
    for _ in range(200):
        ref = f"{site['_reg']['refPrefix']}-{secrets.randbelow(90000) + 10000}"   # SHP-OPS-003
        if not tx.ref_exists(ref):
            return ref
    raise RuntimeError("no free order number")


def place_order(site: dict, store: ShopStore, args: dict, now: datetime | None = None) -> Result:
    """The page's own checkout (REST only; never an LLM tool, ARC-HITL)."""
    now = _clock(now)
    args = args if isinstance(args, dict) else {}
    details, problem = _details(args)
    if problem:
        return problem
    with store.tx(now) as tx:
        basket, slot, problem = _basket(site, tx, args.get("lines"), args.get("giftWrap"), args.get("slotId"),
                                        args.get("expectedTotalP"), now)
        if problem:
            return problem
        basket["summary"] = _basket_summary(site, basket, slot)
        ref = _new_ref(site, tx)
        tx.insert_order({"ref": ref, "basket": basket, "slot": slot, **details})
    return {"ok": True, "ref": ref, "summary": basket["summary"], "totalLabel": basket["labels"]["total"]}


def _hold_or_refusal(tx: ShopTx, hold_id: Any) -> tuple[dict | None, Result | None]:
    if not isinstance(hold_id, str) or not HOLD_ID.match(hold_id):
        return None, refusal("hold_unknown", "holdId")
    record = tx.hold(hold_id)
    if record is None:
        return None, refusal("hold_unknown", "holdId")
    if record["status"] == "expired":
        return None, refusal("hold_expired", "holdId")
    if record["status"] != "held":
        return None, refusal("hold_used", "holdId", status=record["status"])
    return record, None


def confirm_hold(site: dict, store: ShopStore, hold_id: Any, details: dict, now: datetime | None = None) -> Result:
    """ARC-HITL-002: only the shop's REST route, behind a person's click, calls this."""
    now = _clock(now)
    with store.tx(now) as tx:
        record, problem = _hold_or_refusal(tx, hold_id)
        if problem:
            return problem
        cleaned, problem = _details(details if isinstance(details, dict) else {})
        if problem:
            return problem
        ref = _new_ref(site, tx)
        tx.set_hold_status(hold_id, "confirmed", ref)       # first, so the order replaces the hold's claim
        tx.insert_order({"ref": ref, "basket": record["basket"], "slot": record["slot"], "holdId": hold_id,
                         **cleaned})
    return {"ok": True, "ref": ref, "summary": record["basket"]["summary"],
            "totalLabel": record["basket"]["labels"]["total"]}


def decline_hold(store: ShopStore, hold_id: Any, now: datetime | None = None) -> Result:
    now = _clock(now)
    with store.tx(now) as tx:
        record, problem = _hold_or_refusal(tx, hold_id)
        if problem:
            return problem
        tx.set_hold_status(hold_id, "declined")
    return {"ok": True, "status": "declined", "summary": record["basket"]["summary"]}


def _public_lines(basket: dict) -> list[Result]:
    keys = ("productId", "variantId", "variantLabel", "name", "qty", "unitPriceLabel", "lineP", "lineLabel",
            "allergens", "mayContain")
    return [{k: line[k] for k in keys if k in line} for line in basket["lines"]]


def hold_status(store: ShopStore, hold_id: Any, now: datetime | None = None) -> Result:
    """ARC-HITL-003: status, lines, totals and slot; never personal details. `kind` tells
    Hearth's watcher this is an order, and priceLabel/dateIso match the booking status."""
    now = _clock(now)
    if not isinstance(hold_id, str) or not HOLD_ID.match(hold_id):
        return refusal("hold_unknown", "holdId")
    with store.tx(now) as tx:
        record = tx.hold(hold_id)
    if record is None:
        return refusal("hold_unknown", "holdId")
    basket, slot = record["basket"], record["slot"]
    expires = datetime.fromisoformat(record["expires_at"])
    result: Result = {"ok": True, "kind": "order", "holdId": hold_id, "status": record["status"],
                      "summary": basket["summary"], "lines": _public_lines(basket),
                      "subtotalP": basket["subtotalP"], "deliveryP": basket["deliveryP"],
                      "totalP": basket["totalP"], "labels": basket["labels"], "giftWrap": basket["giftWrap"],
                      "priceP": basket["totalP"], "priceLabel": basket["labels"]["total"],
                      "slotId": slot["slotId"], "dateIso": slot["dateIso"], "dateLabel": slot["dateLabel"],
                      "start": slot["start"], "end": slot["end"], "expiresAt": record["expires_at"],
                      "secondsLeft": max(0, int((expires - now).total_seconds()))
                      if record["status"] == "held" else 0}
    if record["status"] == "confirmed":
        result["ref"] = record["ref"]
    return result


def lookup(store: ShopStore, order_no: Any, postcode: Any, now: datetime | None = None) -> Result:
    """Find my order: the order number and postcode. A wrong postcode and an unknown
    number give the same not_found, so order numbers can't be probed."""
    code = normal_postcode(postcode)
    if not isinstance(order_no, str) or code is None:
        return refusal("not_found")
    with store.tx(_clock(now)) as tx:
        record = tx.order(order_no.strip().upper())
    if record is None or record["postcode"] != code:
        return refusal("not_found")
    basket, slot = record["basket"], record["slot"]
    return {"ok": True, "order": {"ref": record["ref"], "status": record["status"], "summary": basket["summary"],
                                  "lines": _public_lines(basket), "totalLabel": basket["labels"]["total"],
                                  "dateIso": slot["dateIso"], "dateLabel": slot["dateLabel"],
                                  "start": slot["start"], "end": slot["end"]}}
