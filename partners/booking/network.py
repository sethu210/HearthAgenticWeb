"""Render a booking site's network and coded-tool shim (ARC-REPO-001, BKG-NET, PLT-ACT-004).

Used by scripts/build.py. Enums (service and category ids) come from site.json at build
time; strings and numbers are bounded; formats are checked in the engine.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from partners.booking.site import service_kind

TEMPLATE = Path(__file__).resolve().parent / "network.hocon.tmpl"
TOOL_CLASSES = ("GetBusinessInfo", "FindSlots", "HoldSlot")


def _kinds(site: dict) -> set[str]:
    return {service_kind(site, s) for s in site["services"]}


def _has_age(site: dict) -> bool:
    return any(service_kind(site, s) == "session" and
               (s["session"].get("ageMin") is not None or s["session"].get("ageMax") is not None)
               for s in site["services"])


def _common_params(site: dict) -> dict:
    services = [s["id"] for s in site["services"]]
    categories = [c["id"] for c in site["categories"]]
    return {
        "serviceId": {"type": "string", "enum": services, "description": "The service id."},
        "category": {"type": "string", "enum": categories, "description": "Who it is for."},
    }


def find_slots_params(site: dict) -> dict:
    props = {
        **_common_params(site),
        "fromDate": {"type": "string", "maxLength": 10, "description": "First date, YYYY-MM-DD."},
        "toDate": {"type": "string", "maxLength": 10, "description": "Last date, YYYY-MM-DD (at most 28 days after fromDate)."},
        "earliest": {"type": "string", "maxLength": 5, "description": "Optional earliest start time, HH:MM (24-hour)."},
        "latest": {"type": "string", "maxLength": 5, "description": "Optional latest start time, HH:MM (24-hour)."},
        "max": {"type": "integer", "minimum": 1, "maximum": 20, "description": "Optional number of slots (default 10)."},
    }
    if "stay" in _kinds(site):
        props["nights"] = {"type": "integer", "minimum": 1, "maximum": 14, "description": "Number of nights."}
    if _has_age(site):
        props["age"] = {"type": "integer", "minimum": 0, "maximum": 17, "description": "The child's age in years."}
    return {"type": "object", "properties": props, "required": ["serviceId", "category", "fromDate", "toDate"]}


def hold_slot_params(site: dict) -> dict:
    props = {
        "slotId": {"type": "string", "maxLength": 80, "description": "The exact slotId from find_slots."},
        **_common_params(site),
        "expectedPriceP": {"type": "integer", "minimum": 0, "maximum": 1000000,
                           "description": "The slot's priceP from find_slots, in pence."},
    }
    if _has_age(site):
        props["age"] = {"type": "integer", "minimum": 0, "maximum": 17, "description": "The child's age in years."}
    return {"type": "object", "properties": props,
            "required": ["slotId", "serviceId", "category", "expectedPriceP"]}


NUMBERED = re.compile(r"[,\s]+(stage|level|grade|step)?\s*\d+$", re.I)


def service_names(site: dict) -> list[str]:
    """Service names for the first sentence: "Swimming lessons, stage 1".."stage 5" become
    one "swimming lessons", so the sentence has no digits (PLT-NET-005)."""
    out: list[str] = []
    for service in site["services"]:
        name = NUMBERED.sub("", service["name"]).lower()
        if name not in out:
            out.append(name)
    return out


def _names(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def values(site: dict, llm: dict) -> dict[str, str]:
    reg = site["_reg"]
    cats = {c["id"]: c["label"] for c in site["categories"]}
    service_list = _names(service_names(site))
    first = (f"You are the assistant for {site['name']}, a fictional {site['businessKind']} in Harrowmere, "
             f"helping with {service_list}.")
    lines = "\n".join(f"  - {s['id']}: {s['name']}, for {', '.join(s['categories'])}"
                      for s in site["services"])
    lines += "\n  Categories: " + "; ".join(f"{c} = {name}" for c, name in cats.items())
    who = "appointment" in _kinds(site)
    text_values = {"@FIRST_SENTENCE@": first, "@CANNOT_DO@": "; ".join(site["cannotDo"]),
                   "@SERVICE_LINES@": lines}
    for key, value in text_values.items():
        if '"""' in value:
            raise ValueError(f"{site['id']}: site text must not contain triple quotes")
    description = f"{site['name']}, a fictional {site['businessKind']} in Harrowmere: {service_list}."
    return {
        **text_values,
        "@WHO_HINT@": "who with, " if who else "",
        "@WHO_FIELD@": "resourceLabel, " if who else "",
        "@NETWORK_DESCRIPTION@": json.dumps(description, ensure_ascii=False),
        "@FRONT_DESCRIPTION@": json.dumps(
            f"The assistant for {site['name']}: services, prices, opening hours and free times. "
            "It can hold a time for 10 minutes; a person confirms on the site. Send the question as the request.",
            ensure_ascii=False),
        "@SITE_ID_JSON@": json.dumps(site["id"]),
        "@FRONT_AGENT_JSON@": json.dumps(reg["frontAgent"]),
        "@SAMPLE_QUERIES@": json.dumps(site["sampleQueries"], ensure_ascii=False),
        "@LLM_CONFIG@": json.dumps(llm),
        "@FIND_SLOTS_PARAMS@": json.dumps(find_slots_params(site)),
        "@HOLD_SLOT_PARAMS@": json.dumps(hold_slot_params(site)),
    }


def render_network(site: dict, llm: dict) -> str:
    text = TEMPLATE.read_text(encoding="utf-8")
    for key, value in values(site, llm).items():
        text = text.replace(key, value)
    return "# Generated by scripts/build.py from partners/booking/network.hocon.tmpl. Do not edit.\n" + text


def shim_source(site_id: str) -> str:
    """A per-site module binding the generic tool classes to one site (ARC-REPO-001)."""
    lines = [f'"""Generated by scripts/build.py for site {site_id}. Do not edit."""', "",
             "from partners.booking.coded_tools import booking_tools as _base", ""]
    for name in TOOL_CLASSES:
        lines += ["", f"class {name}(_base.{name}):", f"    site_id = {site_id!r}", ""]
    return "\n".join(lines)


def shims(site_id: str) -> dict[str, str]:
    """coded_tools/<network>/ files for one site."""
    return {"booking_tools.py": shim_source(site_id)}
