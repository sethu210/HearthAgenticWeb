"""Booking site data: load and validate `partners/sites/<id>/site.json` (BKG-DATA-001).

The validator is declarative Python (no jsonschema dependency). It refuses unknown keys
so a typo can't silently change behaviour. A loaded site also carries `_reg`, the
registry facts from config/sites.json (ref prefix, origin, network, front agent).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from common.config import REPO_ROOT, get_site, load_config, site_origin
from common.dates import WEEKDAYS, is_iso_date, is_time, minutes

SITES_DIR = REPO_ROOT / "partners" / "sites"
SLOT_KINDS = ("appointment", "session", "stay")
ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
DRAMA_PHONE = re.compile(r"^01632 960\d{3}$")             # PLT-DEMO-002
DEMO_EMAIL = re.compile(r"^[a-z0-9._-]+@[a-z0-9.-]+\.example$|^[a-z0-9._-]+@example\.(com|org)$")

TOP_KEYS = {"id", "name", "tagline", "businessKind", "slotKind", "address", "phone", "email", "hours",
            "closedDates", "categories", "services", "resources", "policies", "rules", "cannotDo",
            "sampleQueries", "seedBusyRate", "demoNote"}
OPTIONAL_TOP = {"demoNote"}
SERVICE_KEYS = {"id", "name", "durationMin", "pricesP", "categories", "resources", "session", "stay",
                "notes", "slotKind", "childcare"}
SESSION_KEYS = {"capacity", "sessions", "courseWeeks", "ageMin", "ageMax", "onDates"}
ON_DATES = ("demo_school_closures",)      # common.demo_calendar (PTN-3 holiday club)
STAY_KEYS = {"units", "minNights", "maxNights", "changeoverDays", "checkIn", "checkOut"}
RULE_KEYS = {"bookAheadDays", "minNoticeHours", "maxPerBooking"}


class SiteError(ValueError):
    """site.json is missing or invalid."""


def site_path(site_id: str, sites_dir: Path | None = None) -> Path:
    return (sites_dir or SITES_DIR) / site_id / "site.json"


def has_site_data(site_id: str, sites_dir: Path | None = None) -> bool:
    return site_path(site_id, sites_dir).exists()


def load_site(site_id: str, config: dict | None = None, sites_dir: Path | None = None) -> dict[str, Any]:
    """site.json plus `_reg` from config. Raises SiteError listing every problem."""
    path = site_path(site_id, sites_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise SiteError(f"{site_id}: no site.json") from error
    except json.JSONDecodeError as error:
        raise SiteError(f"{site_id}: site.json is not JSON ({error})") from error
    config = config or load_config()
    reg = get_site(config, site_id)
    # A booking+shop site (Paws, PTN-5) keeps its shop in a `shop` section; partners/shop/site.py reads it.
    shop = data.pop("shop", None) if isinstance(data, dict) else None
    problems = validate_site(data)
    if shop is not None and reg["kind"] != "booking+shop":
        problems.append("a shop section is only for booking+shop sites")
    if isinstance(data, dict) and data.get("id") != site_id:
        problems.append(f"id must be {site_id!r} (the folder name)")
    if problems:
        raise SiteError(f"{site_id}: " + "; ".join(problems))
    return with_registry(data, reg["refPrefix"], site_origin(config, reg),
                         network=reg["network"], front_agent=reg["frontAgent"])


def with_registry(data: dict, ref_prefix: str, origin: str, *, network: str = "",
                  front_agent: str = "", **extra: Any) -> dict[str, Any]:
    return {**data, "_reg": {"refPrefix": ref_prefix, "origin": origin, "network": network,
                             "frontAgent": front_agent, **extra}}


def service_kind(site: dict, service: dict) -> str:
    """A service may override the site's slot kind (Paws: stays and appointments)."""
    return service.get("slotKind") or site["slotKind"]


# --- validation -------------------------------------------------------------------------

def validate_site(data: Any) -> list[str]:
    if not isinstance(data, dict):
        return ["site.json must be an object"]
    p: list[str] = []
    _keys(p, "site", data, TOP_KEYS, TOP_KEYS - OPTIONAL_TOP)
    for key in ("name", "tagline", "businessKind", "address"):
        _text(p, key, data.get(key), 1, 120)
    if data.get("slotKind") not in SLOT_KINDS:
        p.append(f"slotKind must be one of {list(SLOT_KINDS)}")
    if not (isinstance(data.get("phone"), str) and DRAMA_PHONE.match(data["phone"])):
        p.append("phone must be in the Ofcom drama range 01632 960xxx")
    if not (isinstance(data.get("email"), str) and DEMO_EMAIL.match(data["email"])):
        p.append("email must use an example domain")
    if "demoNote" in data:
        _text(p, "demoNote", data["demoNote"], 1, 200)

    _hours(p, data.get("hours"))
    closed = data.get("closedDates")
    if not isinstance(closed, list) or not all(is_iso_date(d) for d in closed):
        p.append("closedDates must be a list of YYYY-MM-DD")

    categories = _id_list(p, "categories", data.get("categories"), {"id", "label"})
    resources = _id_list(p, "resources", data.get("resources"), {"id", "label"})
    services = data.get("services")
    if not isinstance(services, list) or not services:
        p.append("services must be a non-empty list")
        services = []
    seen: set[str] = set()
    for index, service in enumerate(services):
        _service(p, data, index, service, categories, resources, seen)

    policies = data.get("policies")
    if not isinstance(policies, list):
        p.append("policies must be a list")
    else:
        for index, policy in enumerate(policies):
            if not isinstance(policy, dict):
                p.append(f"policies[{index}] must be an object")
                continue
            _keys(p, f"policies[{index}]", policy, {"title", "text"}, {"title", "text"})
            _text(p, f"policies[{index}].title", policy.get("title"), 1, 60)
            _text(p, f"policies[{index}].text", policy.get("text"), 1, 400)

    rules = data.get("rules")
    if not isinstance(rules, dict):
        p.append("rules must be an object")
    else:
        _keys(p, "rules", rules, RULE_KEYS, RULE_KEYS)
        _int(p, "rules.bookAheadDays", rules.get("bookAheadDays"), 1, 365)
        _int(p, "rules.minNoticeHours", rules.get("minNoticeHours"), 0, 168)
        _int(p, "rules.maxPerBooking", rules.get("maxPerBooking"), 1, 1)

    cannot = data.get("cannotDo")
    if not isinstance(cannot, list) or not cannot or not all(_is_text(c, 1, 80) for c in cannot):
        p.append("cannotDo must be a non-empty list of short strings")
    queries = data.get("sampleQueries")
    if not isinstance(queries, list) or not 4 <= len(queries) <= 6 or not all(_is_text(q, 1, 200) for q in queries):
        p.append("sampleQueries must be 4-6 strings, the last one a query the site declines (PLT-NET-003)")
    rate = data.get("seedBusyRate")
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 0 <= rate <= 0.9:
        p.append("seedBusyRate must be a number from 0 to 0.9")
    return p


def _service(p, site, index, service, categories, resources, seen) -> None:
    label = f"services[{index}]"
    if not isinstance(service, dict):
        p.append(f"{label} must be an object")
        return
    _keys(p, label, service, SERVICE_KEYS, {"id", "name", "pricesP", "categories"})
    sid = service.get("id")
    if not (isinstance(sid, str) and ID.match(sid)):
        p.append(f"{label}.id must match {ID.pattern}")
    elif sid in seen:
        p.append(f"{label}: duplicate id {sid}")
    else:
        seen.add(sid)
        label = f"service {sid}"
    _text(p, f"{label}.name", service.get("name"), 1, 60)
    kind = service.get("slotKind") or site.get("slotKind")
    if kind not in SLOT_KINDS:
        p.append(f"{label}.slotKind must be one of {list(SLOT_KINDS)}")
    cats = service.get("categories")
    if not isinstance(cats, list) or not cats or not set(cats) <= categories or len(set(cats)) != len(cats):
        p.append(f"{label}.categories must be distinct ids from categories")
        cats = []
    prices = service.get("pricesP")
    if not isinstance(prices, dict) or set(prices) != set(cats):
        p.append(f"{label}.pricesP must have one price for each of its categories")
    else:
        for cat, price in prices.items():
            _int(p, f"{label}.pricesP.{cat}", price, 0, 1_000_000)
    if "notes" in service:
        _text(p, f"{label}.notes", service["notes"], 0, 300)
    if "childcare" in service and not isinstance(service["childcare"], bool):
        p.append(f"{label}.childcare must be true or false")

    if kind == "appointment":
        _int(p, f"{label}.durationMin", service.get("durationMin"), 5, 600)
        res = service.get("resources")
        if not isinstance(res, list) or not res or not set(res) <= resources:
            p.append(f"{label}.resources must be ids from resources")
    if kind == "session":
        _session(p, label, service.get("session"))
    elif service.get("session") is not None:
        p.append(f"{label}.session is only for session services")
    if kind == "stay":
        _stay(p, label, service.get("stay"))
    elif service.get("stay") is not None:
        p.append(f"{label}.stay is only for stay services")


def _session(p, label, session) -> None:
    if not isinstance(session, dict):
        p.append(f"{label}.session must be an object")
        return
    _keys(p, f"{label}.session", session, SESSION_KEYS, {"capacity", "sessions"})
    _int(p, f"{label}.session.capacity", session.get("capacity"), 1, 200)
    _int(p, f"{label}.session.courseWeeks", session.get("courseWeeks", 1), 1, 20)
    times = session.get("sessions")
    if not isinstance(times, list) or not times:
        p.append(f"{label}.session.sessions must be a non-empty list")
    else:
        for i, item in enumerate(times):
            if not (isinstance(item, dict) and set(item) == {"weekday", "start", "end"}
                    and item["weekday"] in WEEKDAYS and is_time(item["start"]) and is_time(item["end"])
                    and minutes(item["start"]) < minutes(item["end"])):
                p.append(f"{label}.session.sessions[{i}] must be {{weekday, start, end}} with start < end")
    if "onDates" in session and session["onDates"] not in ON_DATES:
        p.append(f"{label}.session.onDates must be one of {list(ON_DATES)}")
    low, high = session.get("ageMin"), session.get("ageMax")
    for key, value in (("ageMin", low), ("ageMax", high)):
        if value is not None:
            _int(p, f"{label}.session.{key}", value, 0, 17)
    if isinstance(low, int) and isinstance(high, int) and low > high:
        p.append(f"{label}.session.ageMin must be <= ageMax")


def _stay(p, label, stay) -> None:
    if not isinstance(stay, dict):
        p.append(f"{label}.stay must be an object")
        return
    _keys(p, f"{label}.stay", stay, STAY_KEYS, {"units", "minNights", "maxNights", "changeoverDays"})
    units = _id_list(p, f"{label}.stay.units", stay.get("units"), {"id", "name", "sleeps"})
    if not units:
        p.append(f"{label}.stay.units must not be empty")
    _int(p, f"{label}.stay.minNights", stay.get("minNights"), 1, 14)
    _int(p, f"{label}.stay.maxNights", stay.get("maxNights"), 1, 14)
    if isinstance(stay.get("minNights"), int) and isinstance(stay.get("maxNights"), int) \
            and stay["minNights"] > stay["maxNights"]:
        p.append(f"{label}.stay.minNights must be <= maxNights")
    days = stay.get("changeoverDays")
    if not isinstance(days, list) or not days or not set(days) <= set(WEEKDAYS):
        p.append(f"{label}.stay.changeoverDays must be weekday names")
    for key in ("checkIn", "checkOut"):
        if key in stay and not is_time(stay[key]):
            p.append(f"{label}.stay.{key} must be HH:MM")


def _hours(p, hours) -> None:
    if not isinstance(hours, list) or not hours:
        p.append("hours must be a non-empty list")
        return
    days = set()
    for i, item in enumerate(hours):
        if not (isinstance(item, dict) and set(item) == {"weekday", "open", "close"}
                and item["weekday"] in WEEKDAYS and is_time(item["open"]) and is_time(item["close"])
                and minutes(item["open"]) < minutes(item["close"])):
            p.append(f"hours[{i}] must be {{weekday, open, close}} with open < close")
            continue
        if item["weekday"] in days:
            p.append(f"hours[{i}]: {item['weekday']} listed twice")
        days.add(item["weekday"])


def _id_list(p, label, items, keys) -> set[str]:
    ids: set[str] = set()
    if not isinstance(items, list):
        p.append(f"{label} must be a list")
        return ids
    for i, item in enumerate(items):
        if not isinstance(item, dict) or set(item) != keys:
            p.append(f"{label}[{i}] must have exactly {sorted(keys)}")
            continue
        if not (isinstance(item["id"], str) and ID.match(item["id"])) or item["id"] in ids:
            p.append(f"{label}[{i}].id must be a unique id")
            continue
        ids.add(item["id"])
        for key in keys - {"id", "sleeps"}:
            _text(p, f"{label}[{i}].{key}", item[key], 1, 60)
        if "sleeps" in keys:
            _int(p, f"{label}[{i}].sleeps", item["sleeps"], 1, 20)
    return ids


def _keys(p, label, obj, allowed, required) -> None:
    for key in sorted(set(obj) - allowed):
        p.append(f"{label}: unknown key {key}")
    for key in sorted(required - set(obj)):
        p.append(f"{label}: missing {key}")


def _is_text(value, low, high) -> bool:
    return isinstance(value, str) and low <= len(value.strip()) <= high


def _text(p, label, value, low, high) -> None:
    if not _is_text(value, low, high):
        p.append(f"{label} must be text of {low}-{high} characters")


def _int(p, label, value, low, high) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        p.append(f"{label} must be a whole number from {low} to {high}")
