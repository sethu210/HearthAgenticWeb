"""Booking engine (BKG-OPS-001..004, BKG-DATA-002/003, ARC-HITL-001).

One set of functions behind both the partner's REST routes (the page) and its coded
tools (the agent), so they always agree (PLT-ACT-001). Every function takes `now`
(timezone-aware) so tests are exact; callers pass None for the clock.

Slot ids are readable and self-describing, so they can be checked without storing slots:
  appointment  <serviceId>.<YYYY-MM-DD>.<HHMM>.<resourceId>
  session      <serviceId>.<YYYY-MM-DD>.<HHMM>             (first session of a course)
  stay         <serviceId>.<YYYY-MM-DD>.<nights>n.<unitId>  (check-in date)
"""

from __future__ import annotations

import random
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Any

from common.demo_calendar import school_closures
from common.dates import (WEEKDAYS, hhmm, is_iso_date, is_time, label, london_datetime, minutes,
                          money_label, parse_date, today_london, to_london)
from partners.booking.site import service_kind
from partners.booking.store import BookingStore, Tx, iso

HOLD_MINUTES = 10
MAX_RANGE_DAYS = 28
BUSY_BLOCK_MIN = 30
DEFAULT_MAX = 10
HOLD_ID = re.compile(r"^[0-9a-f]{32}$")
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
PHONE_PUNCT = re.compile(r"[\s()+\-]")

Result = dict[str, Any]


def refusal(reason: str, field: str | None = None, **extra: Any) -> Result:
    result: Result = {"ok": False, "reason": reason}
    if field:
        result["field"] = field
    result.update(extra)
    return result


def _clock(now: datetime | None) -> datetime:
    return now or datetime.now(timezone.utc)


def _service(site: dict, service_id: Any) -> dict | None:
    return next((s for s in site["services"] if s["id"] == service_id), None)


def _labels(items: list[dict]) -> dict[str, str]:
    return {item["id"]: item.get("label") or item.get("name") for item in items}


def _closed(site: dict, day: date) -> bool:
    return day.isoformat() in site["closedDates"]


def _hours(site: dict, day: date) -> tuple[int, int] | None:
    entry = next((h for h in site["hours"] if h["weekday"] == WEEKDAYS[day.weekday()]), None)
    return (minutes(entry["open"]), minutes(entry["close"])) if entry else None


def _rng(site: dict, *parts: Any) -> random.Random:
    """BKG-DATA-002: deterministic per site, date and resource (str seeds don't use hash())."""
    return random.Random("|".join([site["id"], *map(str, parts)]))


def _price(service: dict, category: str, nights: int | None = None) -> int:
    return service["pricesP"][category] * (nights or 1)


# --- get_info --------------------------------------------------------------------------

def get_info(site: dict, now: datetime | None = None) -> Result:
    """BKG-ACT-001: services with prices per category, hours, closed dates in range, policies."""
    today = today_london(_clock(now))
    horizon = today + timedelta(days=site["rules"]["bookAheadDays"])
    cats, resources = _labels(site["categories"]), _labels(site["resources"])
    services = []
    for service in site["services"]:
        kind = service_kind(site, service)
        entry: Result = {
            "id": service["id"], "name": service["name"], "slotKind": kind,
            "prices": [{"category": c, "categoryLabel": cats[c], "priceP": service["pricesP"][c],
                        "priceLabel": money_label(service["pricesP"][c]) + (" a night" if kind == "stay" else "")}
                       for c in service["categories"]],
        }
        if kind == "appointment":
            entry["durationMin"] = service["durationMin"]
            entry["with"] = [resources[r] for r in service["resources"]]
        if kind == "session":
            s = service["session"]
            entry["session"] = {"capacity": s["capacity"], "courseWeeks": s.get("courseWeeks", 1),
                                "times": s["sessions"], "ageMin": s.get("ageMin"), "ageMax": s.get("ageMax")}
        if kind == "stay":
            s = service["stay"]
            entry["stay"] = {"units": [{"id": u["id"], "name": u["name"], "sleeps": u["sleeps"]} for u in s["units"]],
                             "minNights": s["minNights"], "maxNights": s["maxNights"],
                             "changeoverDays": s["changeoverDays"], "checkIn": s.get("checkIn", "16:00"),
                             "checkOut": s.get("checkOut", "10:00")}
        if service.get("notes"):
            entry["notes"] = service["notes"]
        services.append(entry)
    closed = [{"dateIso": d, "dateLabel": label(d)} for d in sorted(site["closedDates"])
              if today.isoformat() <= d <= horizon.isoformat()]
    result: Result = {
        "ok": True, "name": site["name"], "tagline": site["tagline"], "businessKind": site["businessKind"],
        "todayIso": today.isoformat(), "todayLabel": label(today),
        "address": site["address"], "phone": site["phone"], "email": site["email"],
        "pageUrl": site["_reg"]["origin"] + "/",
        "categories": site["categories"], "services": services, "hours": site["hours"],
        "closedDates": closed, "policies": site["policies"],
        "rules": {**site["rules"], "holdMinutes": HOLD_MINUTES},
        "cannotDo": site["cannotDo"],
    }
    if site.get("demoNote"):
        result["demoNote"] = site["demoNote"]
    return result


# --- slot generation -------------------------------------------------------------------

def _busy_blocks(site: dict, day: date, resource: str, open_min: int, close_min: int) -> list[tuple[int, int]]:
    rng = _rng(site, day.isoformat(), resource)
    rate = site["seedBusyRate"]
    blocks = []
    for start in range(open_min, close_min, BUSY_BLOCK_MIN):
        if rng.random() < rate:
            blocks.append((start, min(start + BUSY_BLOCK_MIN, close_min)))
    return blocks


def _claimed(claims: list[dict], day: str, resource: str) -> list[dict]:
    return [c for c in claims if c["date"] == day and c["resource"] == resource]


def _base_slot(site: dict, service: dict, category: str, slot_id: str, day: date, start: str, end: str,
               price: int) -> Result:
    slot = {"slotId": slot_id, "serviceId": service["id"], "serviceName": service["name"],
            "category": category, "dateIso": day.isoformat(), "dateLabel": label(day),
            "start": start, "end": end, "priceP": price, "priceLabel": money_label(price)}
    if service.get("childcare"):
        slot["childcare"] = True          # Hearth adds a childcare event when it's booked (T-701)
    return slot


def _appointment_slots(site, service, category, day, claims) -> list[tuple[Result, list[dict]]]:
    hours = _hours(site, day)
    if hours is None:
        return []
    open_min, close_min = hours
    duration = service["durationMin"]
    names = _labels(site["resources"])
    out = []
    for resource in service["resources"]:
        busy = _busy_blocks(site, day, resource, open_min, close_min)
        busy += [(c["start"], c["end"]) for c in _claimed(claims, day.isoformat(), resource)]
        start = open_min
        while start + duration <= close_min:
            end = start + duration
            if not any(b0 < end and start < b1 for b0, b1 in busy):
                slot_id = f"{service['id']}.{day.isoformat()}.{hhmm(start).replace(':', '')}.{resource}"
                slot = _base_slot(site, service, category, slot_id, day, hhmm(start), hhmm(end),
                                  _price(service, category))
                slot.update({"resourceId": resource, "resourceLabel": names[resource]})
                out.append((slot, [{"date": day.isoformat(), "resource": resource, "start": start, "end": end}]))
            start += duration
    out.sort(key=lambda item: (item[0]["start"], service["resources"].index(item[0]["resourceId"])))
    return out


def _session_slots(site, service, category, day, claims, today=None) -> list[tuple[Result, list[dict]]]:
    session = service["session"]
    if session.get("onDates") == "demo_school_closures" and \
            day.isoformat() not in school_closures(today or today_london()):
        return []                         # the holiday club runs only on the demo's closure days
    weeks = session.get("courseWeeks", 1)
    out = []
    for item in session["sessions"]:
        if item["weekday"] != WEEKDAYS[day.weekday()]:
            continue
        dates = [day + timedelta(weeks=k) for k in range(weeks)]
        if any(_closed(site, d) for d in dates):
            continue
        key = f"session:{service['id']}:{item['start']}"
        left = session["capacity"]
        for d in dates:
            rng = _rng(site, d.isoformat(), key)
            seeded = sum(1 for _ in range(session["capacity"]) if rng.random() < site["seedBusyRate"])
            left = min(left, session["capacity"] - seeded - len(_claimed(claims, d.isoformat(), key)))
        slot_id = f"{service['id']}.{day.isoformat()}.{item['start'].replace(':', '')}"
        slot = _base_slot(site, service, category, slot_id, day, item["start"], item["end"],
                          _price(service, category))
        slot["placesLeft"] = max(0, left)
        if weeks > 1:
            slot.update({"sessions": weeks, "lastDateIso": dates[-1].isoformat(), "lastDateLabel": label(dates[-1])})
        place = [{"date": d.isoformat(), "resource": key, "start": minutes(item["start"]),
                  "end": minutes(item["end"])} for d in dates]
        out.append((slot, place))
    return out


def _stay_slots(site, service, category, day, claims, nights: int) -> list[tuple[Result, list[dict]]]:
    stay = service["stay"]
    if WEEKDAYS[day.weekday()] not in stay["changeoverDays"]:
        return []
    out = []
    nights_dates = [day + timedelta(days=i) for i in range(nights)]
    checkout = day + timedelta(days=nights)
    for unit in stay["units"]:
        key = f"unit:{unit['id']}"
        free = all(not (_rng(site, d.isoformat(), key).random() < site["seedBusyRate"])
                   and not _claimed(claims, d.isoformat(), key) for d in nights_dates)
        if not free:
            continue
        slot_id = f"{service['id']}.{day.isoformat()}.{nights}n.{unit['id']}"
        slot = _base_slot(site, service, category, slot_id, day, stay.get("checkIn", "16:00"),
                          stay.get("checkOut", "10:00"), _price(service, category, nights))
        slot.update({"nights": nights, "unitId": unit["id"], "unitLabel": unit["name"], "sleeps": unit["sleeps"],
                     "endDateIso": checkout.isoformat(), "endDateLabel": label(checkout)})
        out.append((slot, [{"date": d.isoformat(), "resource": key, "start": 0, "end": 1440}
                           for d in nights_dates]))
    return out


def _day_slots(site, service, category, day, claims, nights=None, today=None) -> list[tuple[Result, list[dict]]]:
    if _closed(site, day):
        return []
    kind = service_kind(site, service)
    if kind == "appointment":
        return _appointment_slots(site, service, category, day, claims)
    if kind == "session":
        return _session_slots(site, service, category, day, claims, today)
    return _stay_slots(site, service, category, day, claims, nights)


def _enough_notice(site: dict, day: date, start: str, now: datetime) -> bool:
    return london_datetime(day, start) >= now + timedelta(hours=site["rules"]["minNoticeHours"])


def summary(site: dict, slot: Result) -> str:
    """One line for a slot, with no personal data: shown on the confirm page and to agents."""
    cats = _labels(site["categories"])
    head = f"{slot['serviceName']}, {cats.get(slot['category'], slot['category'])}"
    if "nights" in slot:
        return (f"{head}: {slot['unitLabel']}, {slot['nights']} night{'s' if slot['nights'] > 1 else ''} "
                f"from {slot['dateLabel']} (check-in {slot['start']}, check-out {slot['endDateLabel']} {slot['end']})")
    text = f"{head}: {slot['dateLabel']} {slot['start']}–{slot['end']}"
    if slot.get("resourceLabel"):
        text += f" with {slot['resourceLabel']}"
    if slot.get("sessions"):
        text += f", {slot['sessions']} weekly sessions to {slot['lastDateLabel']}"
    return text


# --- argument checks ---------------------------------------------------------------------

def _service_and_category(site: dict, args: dict) -> tuple[dict | None, Result | None]:
    service = _service(site, args.get("serviceId"))
    if service is None:
        return None, refusal("unknown_service", "serviceId",
                             allowed=[s["id"] for s in site["services"]])
    if args.get("category") not in service["categories"]:
        return None, refusal("category_not_allowed", "category", allowed=service["categories"])
    return service, None


def _age(site: dict, service: dict, args: dict, required: bool) -> Result | None:
    if service_kind(site, service) != "session":
        return None
    age = args.get("age")
    session = service["session"]
    bounded = session.get("ageMin") is not None or session.get("ageMax") is not None
    if age is None:
        return refusal("age_required", "age") if required and bounded else None
    if isinstance(age, bool) or not isinstance(age, int) or not 0 <= age <= 17:
        return refusal("bad_age", "age", min=0, max=17)
    low, high = session.get("ageMin", 0) or 0, session.get("ageMax", 17)
    high = 17 if high is None else high
    if not low <= age <= high:
        return refusal("age_out_of_range", "age", min=low, max=high)
    return None


def _nights(service: dict, value: Any) -> tuple[int | None, Result | None]:
    stay = service["stay"]
    nights = stay["minNights"] if value is None else value
    if isinstance(nights, bool) or not isinstance(nights, int) or not 1 <= nights <= 14:
        return None, refusal("bad_nights", "nights", min=1, max=14)
    if not stay["minNights"] <= nights <= stay["maxNights"]:
        return None, refusal("nights_out_of_range", "nights", min=stay["minNights"], max=stay["maxNights"])
    return nights, None


# --- find_slots ---------------------------------------------------------------------------

def find_slots(site: dict, store: BookingStore, args: dict, now: datetime | None = None) -> Result:
    """BKG-ACT-002 / REST /api/slots. Read-only apart from lazy hold expiry."""
    now = _clock(now)
    args = args if isinstance(args, dict) else {}
    service, problem = _service_and_category(site, args)
    if problem:
        return problem
    kind = service_kind(site, service)
    for key in ("fromDate", "toDate"):
        if not is_iso_date(args.get(key)):
            return refusal("bad_date", key, format="YYYY-MM-DD")
    start, end = parse_date(args["fromDate"]), parse_date(args["toDate"])
    if end < start:
        return refusal("bad_range", "toDate")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        return refusal("range_too_long", "toDate", maxDays=MAX_RANGE_DAYS)
    for key in ("earliest", "latest"):
        if args.get(key) is not None and not is_time(args[key]):
            return refusal("bad_time", key, format="HH:MM")
    limit = DEFAULT_MAX if args.get("max") is None else args["max"]   # neuro-san sends null for omitted args
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
        return refusal("bad_max", "max", min=1, max=20)
    problem = _age(site, service, args, required=False)
    if problem:
        return problem
    nights = None
    if kind == "stay":
        nights, problem = _nights(service, args.get("nights"))
        if problem:
            return problem

    today = today_london(now)
    horizon = today + timedelta(days=site["rules"]["bookAheadDays"])
    first, last = max(start, today), min(end, horizon)
    if first > last:
        return refusal("date_out_of_range", "fromDate", firstIso=today.isoformat(), lastIso=horizon.isoformat())

    with store.tx(now) as tx:
        claims = tx.claims()
    slots: list[Result] = []
    more = False
    day = first
    while day <= last and not more:
        for slot, _ in _day_slots(site, service, args["category"], day, claims, nights, today):
            if slot.get("placesLeft") == 0 or not _enough_notice(site, day, slot["start"], now):
                continue
            if args.get("earliest") and slot["start"] < args["earliest"]:
                continue
            if args.get("latest") and slot["start"] > args["latest"]:
                continue
            if len(slots) == limit:
                more = True
                break
            slots.append(slot)
        day += timedelta(days=1)
    return {"ok": True, "serviceId": service["id"], "serviceName": service["name"],
            "category": args["category"], "fromIso": first.isoformat(), "toIso": last.isoformat(),
            "todayIso": today.isoformat(), "slots": slots, "more": more}


# --- check / hold / book ------------------------------------------------------------------

def _parse_slot_id(site: dict, service: dict, slot_id: Any) -> tuple[date, str, int | None] | None:
    """(day, start HH:MM, nights) from a slot id, or None if it can't be one of this service's."""
    if not isinstance(slot_id, str) or len(slot_id) > 80:
        return None
    parts = slot_id.split(".")
    kind = service_kind(site, service)
    expected = {"appointment": 4, "session": 3, "stay": 4}[kind]
    if len(parts) != expected or parts[0] != service["id"] or not is_iso_date(parts[1]):
        return None
    day = parse_date(parts[1])
    if kind == "stay":
        match = re.fullmatch(r"(\d{1,2})n", parts[2])
        if not match:
            return None
        return day, service["stay"].get("checkIn", "16:00"), int(match.group(1))
    if not re.fullmatch(r"\d{4}", parts[2]) or not is_time(f"{parts[2][:2]}:{parts[2][2:]}"):
        return None
    return day, f"{parts[2][:2]}:{parts[2][2:]}", None


def _check(site: dict, tx: Tx, args: dict, now: datetime) -> tuple[Result, Result | None, list[dict]]:
    """BKG-OPS-002 refusals in a fixed order. Returns (result, slot, claims)."""
    args = args if isinstance(args, dict) else {}
    service, problem = _service_and_category(site, args)
    if problem:
        return problem, None, []
    parsed = _parse_slot_id(site, service, args.get("slotId"))
    if parsed is None:
        return refusal("slot_unavailable", "slotId"), None, []
    day, start, nights = parsed
    if _closed(site, day):
        return refusal("closed_date", "slotId", dateLabel=label(day)), None, []
    today = today_london(now)
    horizon = today + timedelta(days=site["rules"]["bookAheadDays"])
    if not today <= day <= horizon:
        return refusal("date_out_of_range", "slotId", firstIso=today.isoformat(), lastIso=horizon.isoformat()), None, []
    kind = service_kind(site, service)
    if kind == "stay":
        nights, problem = _nights(service, nights)
        if problem:
            return problem, None, []
        if WEEKDAYS[day.weekday()] not in service["stay"]["changeoverDays"]:
            return refusal("not_changeover_day", "slotId", changeoverDays=service["stay"]["changeoverDays"]), None, []
    problem = _age(site, service, args, required=True)
    if problem:
        return problem, None, []
    if not _enough_notice(site, day, start, now):
        return refusal("too_little_notice", "slotId", minNoticeHours=site["rules"]["minNoticeHours"]), None, []
    found = next(((slot, claims) for slot, claims in _day_slots(site, service, args["category"], day,
                                                                tx.claims(), nights, today)
                  if slot["slotId"] == args["slotId"]), None)
    if found is None:
        return refusal("slot_unavailable", "slotId"), None, []
    slot, claims = found
    if slot.get("placesLeft") == 0:
        return refusal("no_places_left", "slotId"), None, []
    if "expectedPriceP" in args:
        expected = args["expectedPriceP"]
        if isinstance(expected, bool) or not isinstance(expected, int):
            return refusal("bad_price", "expectedPriceP"), None, []
        if expected != slot["priceP"]:                      # PLT-ACT-006
            return refusal("price_changed", "expectedPriceP", priceP=slot["priceP"],
                           priceLabel=slot["priceLabel"]), None, []
    slot = {**slot, "summary": summary(site, slot)}
    slot.pop("placesLeft", None)
    return {"ok": True, "slot": slot, "summary": slot["summary"], "priceP": slot["priceP"],
            "priceLabel": slot["priceLabel"]}, slot, claims


def check_booking(site: dict, store: BookingStore, args: dict, now: datetime | None = None) -> Result:
    """Read-only: would this slot be bookable now?"""
    now = _clock(now)
    with store.tx(now) as tx:
        return _check(site, tx, args, now)[0]


def hold(site: dict, store: BookingStore, args: dict, now: datetime | None = None) -> Result:
    """BKG-ACT-005 / ARC-HITL-001: a 10-minute hold with no personal data."""
    now = _clock(now)
    args = args if isinstance(args, dict) else {}
    if "expectedPriceP" not in args:
        return refusal("bad_price", "expectedPriceP")
    with store.tx(now) as tx:
        result, slot, claims = _check(site, tx, args, now)
        if not result["ok"]:
            return result
        expires = now + timedelta(minutes=HOLD_MINUTES)
        hold_id = secrets.token_hex(16)                     # 128-bit (BKG-OPS-004)
        tx.insert_hold({"holdId": hold_id, "slotId": slot["slotId"], "serviceId": slot["serviceId"],
                        "category": slot["category"], "priceP": slot["priceP"], "slot": slot,
                        "claims": claims, "expiresAt": iso(expires)})
    return {"ok": True, "holdId": hold_id, "summary": slot["summary"], "priceP": slot["priceP"],
            "priceLabel": slot["priceLabel"], "confirmUrl": f"{site['_reg']['origin']}/confirm?hold={hold_id}",
            "expiresAt": iso(expires),
            "expiresLabel": f"Held until {to_london(expires).strftime('%H:%M')} ({HOLD_MINUTES} minutes)"}


def _details(args: dict) -> tuple[Result | None, Result | None]:
    """Name 1-60, email shape, phone 10-13 digits if given, notes <= 200 (BKG-OPS-002)."""
    name = args.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
        return None, refusal("bad_name", "name", max=60)
    email = args.get("email")
    if not isinstance(email, str) or len(email.strip()) > 254 or not EMAIL.match(email.strip()):
        return None, refusal("bad_email", "email")
    phone = args.get("phone") or ""
    if not isinstance(phone, str):
        return None, refusal("bad_phone", "phone")
    digits = PHONE_PUNCT.sub("", phone)
    if phone.strip() and (not digits.isdigit() or not 10 <= len(digits) <= 13):
        return None, refusal("bad_phone", "phone", minDigits=10, maxDigits=13)
    notes = args.get("notes") or ""
    if not isinstance(notes, str) or len(notes) > 200:
        return None, refusal("notes_too_long", "notes", max=200)
    name = " ".join(name.split())
    return {"name": name, "lastName": name.split()[-1].casefold(), "email": email.strip(),
            "phone": phone.strip(), "notes": notes.strip()}, None


def _new_ref(site: dict, tx: Tx) -> str:
    for _ in range(200):
        ref = f"{site['_reg']['refPrefix']}-{secrets.randbelow(9000) + 1000}"   # BKG-OPS-003
        if not tx.ref_exists(ref):
            return ref
    raise RuntimeError("no free booking reference")


def book(site: dict, store: BookingStore, args: dict, now: datetime | None = None) -> Result:
    """The page's own booking form (REST only; never an LLM tool, ARC-HITL)."""
    now = _clock(now)
    args = args if isinstance(args, dict) else {}
    details, problem = _details(args)
    if problem:
        return problem
    if "expectedPriceP" not in args:
        return refusal("bad_price", "expectedPriceP")
    with store.tx(now) as tx:
        result, slot, claims = _check(site, tx, args, now)
        if not result["ok"]:
            return result
        ref = _new_ref(site, tx)
        tx.insert_booking({"ref": ref, "slotId": slot["slotId"], "serviceId": slot["serviceId"],
                           "category": slot["category"], "priceP": slot["priceP"], "slot": slot,
                           "claims": claims, **details})
    return {"ok": True, "ref": ref, "summary": slot["summary"], "priceLabel": slot["priceLabel"]}


def _hold_or_refusal(tx: Tx, hold_id: Any) -> tuple[dict | None, Result | None]:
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


def confirm_hold(site: dict, store: BookingStore, hold_id: Any, details: dict,
                 now: datetime | None = None) -> Result:
    """ARC-HITL-002: only the partner's REST route, behind a person's click, calls this."""
    now = _clock(now)
    with store.tx(now) as tx:
        record, problem = _hold_or_refusal(tx, hold_id)
        if problem:
            return problem
        cleaned, problem = _details(details if isinstance(details, dict) else {})
        if problem:
            return problem
        ref = _new_ref(site, tx)
        tx.insert_booking({"ref": ref, "slotId": record["slot_id"], "serviceId": record["service_id"],
                           "category": record["category"], "priceP": record["price_p"], "slot": record["slot"],
                           "claims": record["claims"], "holdId": hold_id, **cleaned})
        tx.set_hold_status(hold_id, "confirmed", ref)
    return {"ok": True, "ref": ref, "summary": record["slot"]["summary"],
            "priceLabel": record["slot"]["priceLabel"]}


def decline_hold(store: BookingStore, hold_id: Any, now: datetime | None = None) -> Result:
    now = _clock(now)
    with store.tx(now) as tx:
        record, problem = _hold_or_refusal(tx, hold_id)
        if problem:
            return problem
        tx.set_hold_status(hold_id, "declined")
    return {"ok": True, "status": "declined", "summary": record["slot"]["summary"]}


def hold_status(store: BookingStore, hold_id: Any, now: datetime | None = None) -> Result:
    """BKG-OPS-004 / ARC-HITL-003: status and slot facts, never personal details."""
    now = _clock(now)
    if not isinstance(hold_id, str) or not HOLD_ID.match(hold_id):
        return refusal("hold_unknown", "holdId")
    with store.tx(now) as tx:
        record = tx.hold(hold_id)
    if record is None:
        return refusal("hold_unknown", "holdId")
    slot = record["slot"]
    expires = datetime.fromisoformat(record["expires_at"])
    result: Result = {"ok": True, "holdId": hold_id, "status": record["status"], "summary": slot["summary"],
                      "serviceId": slot["serviceId"], "serviceName": slot["serviceName"],
                      "category": slot["category"], "dateIso": slot["dateIso"], "dateLabel": slot["dateLabel"],
                      "start": slot["start"], "end": slot["end"], "priceP": slot["priceP"],
                      "priceLabel": slot["priceLabel"], "expiresAt": record["expires_at"],
                      "secondsLeft": max(0, int((expires - now).total_seconds()))
                      if record["status"] == "held" else 0}
    for key in ("resourceLabel", "unitLabel", "nights", "endDateIso", "endDateLabel", "sessions", "lastDateIso",
                "childcare"):
        if key in slot:
            result[key] = slot[key]
    if record["status"] == "confirmed":
        result["ref"] = record["ref"]
    return result


# --- find my booking ----------------------------------------------------------------------

def _own_booking(tx: Tx, ref: Any, last_name: Any) -> tuple[dict | None, Result | None]:
    if not isinstance(ref, str) or not isinstance(last_name, str) or not last_name.strip():
        return None, refusal("not_found")
    record = tx.booking(ref.strip().upper())
    if record is None or record["last_name"] != " ".join(last_name.split()).split()[-1].casefold():
        return None, refusal("not_found")                    # same answer either way: no probing
    return record, None


def _public_booking(record: dict) -> Result:
    slot = record["slot"]
    return {"ref": record["ref"], "status": record["status"], "summary": slot["summary"],
            "dateIso": slot["dateIso"], "dateLabel": slot["dateLabel"], "start": slot["start"],
            "priceLabel": slot["priceLabel"]}


def lookup(store: BookingStore, ref: Any, last_name: Any, now: datetime | None = None) -> Result:
    with store.tx(_clock(now)) as tx:
        record, problem = _own_booking(tx, ref, last_name)
    return problem or {"ok": True, "booking": _public_booking(record)}


def cancel(store: BookingStore, ref: Any, last_name: Any, now: datetime | None = None) -> Result:
    with store.tx(_clock(now)) as tx:
        record, problem = _own_booking(tx, ref, last_name)
        if problem:
            return problem
        if record["status"] == "cancelled":
            return refusal("already_cancelled")
        tx.set_booking_status(record["ref"], "cancelled")
    return {"ok": True, "booking": {**_public_booking(record), "status": "cancelled"}}
