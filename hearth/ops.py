"""Household operations (HUB-OPS-002). REST routes and coded tools both call these.

Every function takes the Store and a household id and returns {ok:true, ...} or
{ok:false, reason, field?} (PLT-ACT-002). `today` defaults to London's today on each call.
"""

from __future__ import annotations

import copy
import re
from datetime import date, timedelta
from typing import Any

from common.config import load_config, site_origin
from hearth import seed as seed_module
from hearth.logic import briefing as briefing_logic
from hearth.logic import chores, clashes, ics, kit, meters, money, reminders, renewals
from hearth.logic.dates import (add_months, age_on, dated, is_iso_date, is_time, label, money_label,
                                month_end, parse_date, today_london, week_start)
from hearth.logic.feed import agenda, medicines_on
from hearth.logic.free_slots import MAX_CANDIDATES, UnknownMember, free_slots
from hearth.schema import (BUDGET_KEYS, CATEGORIES, DATE, MAX_TRANSACTIONS, METER, OCCASION_STATUS,
                           SECTIONS, TIMELINE_KINDS, TRANSACTION, VALUE_SECTIONS, E, I, L, O, S,
                           SchemaError, check_record, check_value, empty_doc)
from hearth.store import Result, Store, now_iso, refusal

ID_PREFIX = {"members": "m", "pets": "p", "checkups": "c", "vehicles": "v", "home": "h",
             "renewals": "r", "documents": "d", "schemes": "s", "events": "e", "tasks": "t",
             "clubs": "k", "chores": "ch", "medicines": "md", "occasions": "o", "trips": "tr",
             "bookings": "b"}
MEMBER_LINKED = ("checkups", "documents", "clubs", "chores", "medicines")   # removed with the member
MEMBER_OPTIONAL = ("events", "tasks")                                     # memberId cleared
RECORD_SECTIONS = ("checkups", "vehicles", "home", "renewals", "documents", "schemes", "pets",
                   "occasions", "trips", "bookings")
GET_RECORDS_SECTIONS = RECORD_SECTIONS + ("providers", "money_summary", "school_terms", "clubs")


def _today(today: date | None) -> date:
    return today or today_london()


def _load(store: Store, household_id: str) -> dict | None:
    if not isinstance(household_id, str) or not household_id:
        return None
    return store.load(household_id)


def next_id(doc: dict, section: str) -> str:
    prefix = ID_PREFIX[section]
    numbers = [int(m[1]) for r in doc[section] if (m := re.fullmatch(rf"{prefix}(\d+)", r["id"]))]
    return f"{prefix}{max(numbers, default=0) + 1}"


def _find(doc: dict, section: str, record_id: Any) -> dict | None:
    return next((r for r in doc[section] if r["id"] == record_id), None)


# ---------------------------------------------------------------------- whole document

def public_state(doc: dict) -> dict:
    """The document for the page: undo entries summarised (no snapshots)."""
    state = copy.deepcopy(doc)
    state["undo"] = [{"id": u["id"], "label": u["label"], "at": u["at"]} for u in doc["undo"]]
    return state


def get_state(store: Store, household_id: str) -> Result:
    doc = _load(store, household_id)
    return {"ok": True, "state": public_state(doc) if doc else None}


def export_doc(store: Store, household_id: str) -> Result:
    doc = _load(store, household_id)
    if doc is None:
        return refusal("no_household")
    exported = copy.deepcopy(doc)
    exported["undo"] = []
    return {"ok": True, "doc": exported}


def import_doc(store: Store, household_id: str, doc: Any) -> Result:
    """HUB-DATA-003: validated; invalid input is refused with a reason."""
    if not isinstance(doc, dict):
        return refusal("not_object")
    return store.replace(household_id, {**doc, "version": 0, "undo": []})


def load_demo(store: Store, household_id: str, today: date | None = None) -> Result:
    return store.replace(household_id, seed_module.seed(_today(today)))


def start_empty(store: Store, household_id: str) -> Result:
    return store.replace(household_id, empty_doc())


def delete_all(store: Store, household_id: str) -> Result:
    store.delete_all(household_id)
    return {"ok": True}


def undo(store: Store, household_id: str, undo_id: Any) -> Result:
    if not isinstance(undo_id, str):
        return refusal("unknown_undo", "undoId")
    return store.undo(household_id, undo_id)


# ---------------------------------------------------------------------- views

RECENT_HOLDS = 5


def get_overview(store: Store, household_id: str, today: date | None = None) -> Result:
    """HUB-ACT-001: household facts for the assistant. No transactions."""
    doc = _load(store, household_id)
    if doc is None:
        return refusal("no_household")
    t = _today(today)
    horizon = (t + timedelta(days=13)).isoformat()
    upcoming = []
    for entry_day in agenda(doc, t, 14):
        for entry in entry_day["entries"]:
            if entry["kind"] in ("event", "club", "task", "booking", "closure"):
                upcoming.append({"dateIso": entry_day["dateIso"], "dateLabel": entry_day["dateLabel"],
                                 **{k: v for k, v in entry.items() if v is not None}})
    budgets = doc["money"]["budgets"]
    return {
        "ok": True,
        "today": dated(t),
        "members": [{"id": m["id"], "firstName": m["firstName"], "role": m["role"],
                     "age": age_on(m["birthYear"], t) if m.get("birthYear") else None,
                     "sizes": m.get("sizes"), "dietary": m.get("dietary") or [],
                     "allergens": m.get("allergens") or []} for m in doc["members"]],
        "pets": [{"id": p["id"], "name": p["name"], "species": p.get("species")} for p in doc["pets"]],
        "briefing": briefing_logic.briefing(doc, t)[:15],
        "next14Days": upcoming,
        "throughIso": horizon,
        "availability": doc["availability"],
        "pantry": doc["pantry"],
        "budgets": {key: money_label(value) for key, value in budgets.items()},
        # T-804: what became of the latest holds, so "did that get booked?" has a true answer
        "recentHolds": [{"partnerName": partner_name(w["partner"]), "summary": w["summary"],
                         "status": w["status"], **({"ref": w["ref"]} if w.get("ref") else {})}
                        for w in store.watches(household_id, limit=RECENT_HOLDS)],
        "version": doc["version"],
    }


def providers() -> list[dict[str, Any]]:
    """The Harrowmere partner directory: config plus service names from each built site.json."""
    import json

    from partners.booking.site import site_path    # data files only; no partner code runs here

    config = load_config()
    out = []
    for s in config["sites"]:
        if s["kind"] == "hub":
            continue
        services: list[str] = []
        path = site_path(s["id"])
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                # Booking sites list services; shops list their categories (SHP-DATA-001).
                services = [x.get("name") or x["label"] for x in data.get("services") or data["categories"]]
            except (ValueError, KeyError, TypeError):
                services = []
        out.append({"id": s["id"], "name": s["name"], "kind": s["kind"], "tier": s["tier"],
                    "services": services, "built": bool(services), "pageUrl": site_origin(config, s) + "/"})
    return out


def money_summary(doc: dict, today: date, week_start_iso: str | None = None) -> dict[str, Any]:
    """HUB-LOGIC-007/008/009 results: payees and totals, no individual transactions."""
    txs = doc["money"]["transactions"]
    overrides = doc["money"].get("overrides") or {}
    start = week_start(parse_date(week_start_iso)) if week_start_iso else week_start(today)
    found = money.recurring(txs, overrides)
    return {"weekly": money.weekly(txs, doc["money"]["budgets"], start.isoformat(), overrides),
            "recurring": found, "bills": bills_calendar(found, today),
            "renewals": renewals.radar(doc, today)}


def bills_calendar(found: list[dict], today: date, days: int = 45) -> list[dict[str, Any]]:
    """Next expected date of each recurring payment within `days`."""
    out = []
    for item in found:
        last = parse_date(item["lastIso"])
        step = (lambda d: add_months(d, 1)) if item["cadence"] == "monthly" else (lambda d: add_months(d, 12))
        due = step(last)
        while due < today:
            due = step(due)
        if (due - today).days <= days:
            out.append({"payee": item["payee"], "category": item["category"], "dueIso": due.isoformat(),
                        "dueLabel": label(due), "expectedP": item["lastP"], "expectedLabel": item["lastLabel"]})
    out.sort(key=lambda b: (b["dueIso"], b["payee"]))
    return out


def get_records(store: Store, household_id: str, section: Any, today: date | None = None) -> Result:
    """HUB-ACT-002."""
    if section not in GET_RECORDS_SECTIONS:
        return refusal("unknown_section", "section", allowed=list(GET_RECORDS_SECTIONS))
    doc = _load(store, household_id)
    if doc is None:
        return refusal("no_household")
    t = _today(today)
    if section == "providers":
        records: Any = providers()
    elif section == "money_summary":
        records = money_summary(doc, t)
    elif section == "school_terms":
        records = doc["schoolTerms"]
    else:
        records = doc[section]
    return {"ok": True, "section": section, "records": records, "today": dated(t)}


def get_money_summary(store: Store, household_id: str, args: dict | None = None,
                      today: date | None = None) -> Result:
    doc = _load(store, household_id)
    if doc is None:
        return refusal("no_household")
    week = (args or {}).get("weekStart")
    if week is not None and not is_iso_date(week):
        return refusal("bad_date", "weekStart")
    return {"ok": True, **money_summary(doc, _today(today), week)}


def money_view(store: Store, household_id: str, today: date | None = None) -> Result:
    """The Money module: summary plus meter trends and recent transactions (page only)."""
    doc = _load(store, household_id)
    if doc is None:
        return refusal("no_household")
    t = _today(today)
    overrides = doc["money"].get("overrides") or {}
    recent = sorted(money.with_categories(doc["money"]["transactions"], overrides),
                    key=lambda tx: tx["date"], reverse=True)[:50]
    return {"ok": True, **money_summary(doc, t), "meters": meters.trend(doc["money"]["meters"]),
            "recent": recent, "budgets": doc["money"]["budgets"], "overrides": overrides,
            "categories": list(CATEGORIES)}


def due_items(store: Store, household_id: str, args: dict | None = None, today: date | None = None) -> Result:
    """ARC-REM-001 / T-601: what is overdue or due soon, and the digest (at most 6 lines).
    With save=true the digest is written for the Today page (the daily 06:30 run)."""
    args = args if isinstance(args, dict) else {}
    save = args.get("save")
    if save is not None and not isinstance(save, bool):
        return refusal("not_boolean", "save")
    doc = _load(store, household_id)
    if doc is None:
        return refusal("no_household")
    t = _today(today)
    items = reminders.due_items(doc, t)
    lines = reminders.digest_lines(items, t)
    if save:
        store.add_digest(household_id, "\n".join(lines))
    return {"ok": True, "today": dated(t), "items": items[:20], "count": len(items), "lines": lines,
            "saved": bool(save)}


def today_view(store: Store, household_id: str, today: date | None = None) -> Result:
    """HUB-UI-001: briefing, kit today and tomorrow, medicines today, chores this week."""
    doc = _load(store, household_id)
    if doc is None:
        return refusal("no_household")
    t = _today(today)
    names = {m["id"]: m["firstName"] for m in doc["members"]}
    meds = [{"id": m["id"], "label": m["label"], "times": m.get("times") or [],
             "firstName": names.get(m.get("memberId"))} for m in medicines_on(doc, t)]
    return {"ok": True, "today": dated(t), "briefing": briefing_logic.briefing(doc, t),
            "kitToday": kit.kit_for_day(doc, t.isoformat()),
            "kitTomorrow": kit.kit_for_day(doc, (t + timedelta(days=1)).isoformat()),
            "medicines": meds, "chores": chores.tally(doc, t.isoformat()),
            "digest": store.latest_digest(household_id), "version": doc["version"]}


def agenda_view(store: Store, household_id: str, from_iso: str | None = None, days: int = 14,
                today: date | None = None) -> Result:
    """HUB-UI-002: 14-day agenda with clash markers."""
    doc = _load(store, household_id)
    if doc is None:
        return refusal("no_household")
    if from_iso is not None and not is_iso_date(from_iso):
        return refusal("bad_date", "from")
    start = parse_date(from_iso) if from_iso else _today(today)
    days = max(1, min(int(days), 62))
    end = start + timedelta(days=days - 1)
    return {"ok": True, "days": agenda(doc, start, days),
            "clashes": clashes.clashes(doc, start.isoformat(), end.isoformat())}


def ics_export(store: Store, household_id: str, today: date | None = None) -> Result:
    """HUB-UI-002 "Export reminders (.ics)": dated items in the next 12 months."""
    doc = _load(store, household_id)
    if doc is None:
        return refusal("no_household")
    t = _today(today)
    until = add_months(t, 12).isoformat()
    names = {m["id"]: m["firstName"] for m in doc["members"]}
    items: list[dict[str, Any]] = []

    def add(item_id: str, title: str, day: date | str, start=None, end=None) -> None:
        iso = day if isinstance(day, str) else day.isoformat()
        if t.isoformat() <= iso <= until:
            items.append({"id": item_id, "title": title, "date": iso, "start": start, "end": end})

    for event in doc["events"]:
        add(event["id"], event["title"], event["date"], event.get("start"), event.get("end"))
    for task in doc["tasks"]:
        if task["status"] == "open" and task.get("due"):
            add(task["id"], task["title"], task["due"])
    for checkup in doc["checkups"]:
        if checkup.get("lastDone"):
            due = add_months(parse_date(checkup["lastDone"]), checkup["intervalMonths"])
            add(f"{checkup['id']}-due", f"{names.get(checkup['memberId'], '')} {checkup['kind']} check-up due".strip(), due)
    for renewal in doc["renewals"]:
        add(f"{renewal['id']}-end", f"{renewal['kind'].replace('_', ' ').capitalize()} renewal", renewal["endDate"])
    for vehicle in doc["vehicles"]:
        for key, name in (("motDue", "MOT"), ("serviceDue", "Service"), ("taxDue", "Car tax")):
            if vehicle.get(key):
                add(f"{vehicle['id']}-{key}", f"{vehicle['label']}: {name} due", vehicle[key])
    for document in doc["documents"]:
        add(f"{document['id']}-exp", f"{names.get(document.get('memberId'), '')} "
            f"{document['kind'].replace('_', ' ')} expires".strip(), month_end(document["expires"]))
    for scheme in doc["schemes"]:
        add(f"{scheme['id']}-next", scheme["name"], scheme["next"])
    for occasion in doc["occasions"]:
        add(occasion["id"], f"{occasion['who']}'s {occasion['kind']}", occasion["date"])
    for booking in doc["bookings"]:
        if booking.get("date"):
            add(booking["id"], booking["summary"], booking["date"])
    for pet in doc["pets"]:
        for i, vaccine in enumerate(pet.get("vaccines") or []):
            add(f"{pet['id']}-vac{i}", f"{pet['name']}: {vaccine['name']} vaccine", vaccine["due"])
    items.sort(key=lambda i: (i["date"], i["id"]))
    return {"ok": True, "ics": ics.build(items), "count": len(items)}


# ---------------------------------------------------------------------- free slots

def find_free_slots(store: Store, household_id: str, args: Any, today: date | None = None) -> Result:
    """HUB-ACT-003."""
    doc = _load(store, household_id)
    if doc is None:
        return refusal("no_household")
    if not isinstance(args, dict):
        return refusal("bad_args")
    member_id, candidates = args.get("memberId"), args.get("candidates")
    if not isinstance(member_id, str) or len(member_id) > 10:
        return refusal("unknown_member", "memberId")
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= MAX_CANDIDATES:
        return refusal("bad_candidates", "candidates", max=MAX_CANDIDATES)
    try:
        result = free_slots(doc, candidates, member_id, _today(today))
    except UnknownMember:
        return refusal("unknown_member", "memberId")
    return {"ok": True, **result}


# ---------------------------------------------------------------------- assistant writes

def _check_timeline_item(doc: dict, item: Any, index: int) -> Result | None:
    path = f"items[{index}]"
    if not isinstance(item, dict):
        return refusal("not_object", path)
    allowed = {"type", "title", "date", "start", "end", "memberId", "kind", "amountP"}
    for key in item:
        if key not in allowed:
            return refusal("unknown_field", f"{path}.{key}")
    if item.get("type") not in ("event", "task"):
        return refusal("bad_choice", f"{path}.type")
    title = item.get("title")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 80:
        return refusal("bad_title", f"{path}.title")
    if not is_iso_date(item.get("date")):
        return refusal("bad_date", f"{path}.date")
    for key in ("start", "end"):
        if item.get(key) is not None and not is_time(item[key]):
            return refusal("bad_time", f"{path}.{key}")
    if item.get("memberId") is not None and not _find(doc, "members", item["memberId"]):
        return refusal("unknown_member", f"{path}.memberId")
    if item.get("kind") is not None and item["kind"] not in TIMELINE_KINDS:
        return refusal("bad_choice", f"{path}.kind")
    amount = item.get("amountP")
    if amount is not None and (not isinstance(amount, int) or isinstance(amount, bool)
                               or not 0 <= amount <= 10**7):
        return refusal("out_of_range", f"{path}.amountP")
    return None


def add_timeline_items(store: Store, household_id: str, items: Any, source: str = "assistant") -> Result:
    """HUB-ACT-004: add events/tasks with one undo entry."""
    if not isinstance(items, list) or not 1 <= len(items) <= 20:
        return refusal("bad_items", "items", max=20)

    def change(doc: dict) -> Result:
        added = []
        for index, item in enumerate(items):
            if problem := _check_timeline_item(doc, item, index):
                return problem
            if item["type"] == "event":
                record = {"id": next_id(doc, "events"), "date": item["date"], "start": item.get("start"),
                          "end": item.get("end"), "title": item["title"].strip(),
                          "memberId": item.get("memberId"), "kind": item.get("kind") or "other",
                          "source": source, "recurring": None}
                if item.get("amountP") is not None:
                    record["amountP"] = item["amountP"]
                doc["events"].append(record)
            else:
                record = {"id": next_id(doc, "tasks"), "title": item["title"].strip(), "due": item["date"],
                          "memberId": item.get("memberId"), "status": "open", "source": source}
                if item.get("amountP") is not None:
                    record["amountP"] = item["amountP"]
                doc["tasks"].append(record)
            added.append(record["id"])
        return {"ok": True, "added": added}

    noun = "item" if len(items) == 1 else "items"
    return store.mutate(household_id, change, undo_label=f"Added {len(items)} {noun}")


UPDATE_OPS: dict[str, tuple[str, dict[str, Any]]] = {     # op -> (section of `id`, allowed fields)
    "checkup_done": ("checkups", {"date": "date"}),
    "checkup_booked": ("checkups", {"date": "date!"}),
    "size_update": ("members", {"clothing": "str20", "shoe": "str20"}),
    "renewal_update": ("renewals", {"endDate": "date", "annualP": "pence", "lastYearP": "pence",
                                    "provider": "str60"}),
    "add_booking": ("partner", {"ref": "str40!", "summary": "str120!", "date": "date"}),
    "occasion_update": ("occasions", {"status": "status", "budgetP": "pence", "ideas": "ideas"}),
    "packing_set": ("trips", {"packing": "packing!"}),
    "chore_done": ("chores", {"date": "date"}),
}
PAGE_OPS: dict[str, tuple[str, dict[str, Any]]] = {       # page-only (REST), not for the assistant
    "task_done": ("tasks", {}),
    "task_reopen": ("tasks", {}),
    "chore_undone": ("chores", {"date": "date!"}),
}
def _check_fields(spec: dict[str, str], fields: dict) -> Result | None:
    kinds = {"date": DATE, "str20": S(20), "str40": S(40, 1), "str60": S(60), "str120": S(120, 1),
             "pence": I(0, 10**8), "status": E(*OCCASION_STATUS), "ideas": L(S(80), 20),
             "packing": SECTIONS["trips"]["packing"]}
    for key in fields:
        if key not in spec:
            return refusal("unknown_field", f"fields.{key}")
    for key, kind in spec.items():
        required = kind.endswith("!")
        kind = kind.rstrip("!")
        value = fields.get(key)
        if value is None:
            if required:
                return refusal("required", f"fields.{key}")
            continue
        try:
            check_value(kinds[kind], value, f"fields.{key}")
        except SchemaError as error:
            return refusal(error.reason, error.field)
    return None


def update_record(store: Store, household_id: str, args: Any, today: date | None = None,
                  *, page: bool = False) -> Result:
    """HUB-ACT-005 (and page-only ops when page=True). Unknown ids/fields change nothing."""
    if not isinstance(args, dict):
        return refusal("bad_args")
    ops = {**UPDATE_OPS, **(PAGE_OPS if page else {})}
    op, record_id, fields = args.get("op"), args.get("id"), args.get("fields") or {}
    if op not in ops:
        return refusal("unknown_op", "op", allowed=list(ops))
    if not isinstance(record_id, str) or not 1 <= len(record_id) <= 40:
        return refusal("unknown_id", "id")
    if not isinstance(fields, dict):
        return refusal("not_object", "fields")
    section, spec = ops[op]
    if problem := _check_fields(spec, fields):
        return problem
    t = _today(today)

    def change(doc: dict) -> Result:
        if section == "partner":
            if record_id not in {p["id"] for p in providers()}:
                return refusal("unknown_id", "id")
            booking = {"id": next_id(doc, "bookings"), "provider": record_id, "ref": fields["ref"],
                       "summary": fields["summary"], "date": fields.get("date")}
            doc["bookings"].append(booking)
            return {"ok": True, "id": booking["id"]}
        record = _find(doc, section, record_id)
        if record is None:
            return refusal("unknown_id", "id")
        if op == "checkup_done":
            record["lastDone"] = fields.get("date") or t.isoformat()
            record["bookedFor"] = None
        elif op == "checkup_booked":
            record["bookedFor"] = fields["date"]
        elif op == "size_update":
            if not fields:
                return refusal("required", "fields")
            sizes = dict(record.get("sizes") or {})
            sizes.update({k: v for k, v in fields.items() if v is not None})
            sizes["checked"] = t.isoformat()
            record["sizes"] = sizes
        elif op in ("renewal_update", "occasion_update"):
            if not fields:
                return refusal("required", "fields")
            record.update({k: v for k, v in fields.items() if v is not None})
        elif op == "packing_set":
            record["packing"] = fields["packing"]
        elif op == "chore_done":
            day = fields.get("date") or t.isoformat()
            record["doneDates"] = sorted(set(record.get("doneDates") or []) | {day})
        elif op == "chore_undone":
            record["doneDates"] = [d for d in record.get("doneDates") or [] if d != fields["date"]]
        elif op == "task_done":
            record["status"] = "done"
        elif op == "task_reopen":
            record["status"] = "open"
        return {"ok": True, "id": record_id}

    return store.mutate(household_id, change, undo_label=_op_label(op))


def _op_label(op: str) -> str:
    return {"checkup_done": "Marked check-up done", "checkup_booked": "Marked check-up booked",
            "size_update": "Updated sizes", "renewal_update": "Updated renewal",
            "add_booking": "Logged booking", "occasion_update": "Updated occasion",
            "packing_set": "Set packing list", "chore_done": "Ticked chore",
            "chore_undone": "Unticked chore", "task_done": "Marked task done",
            "task_reopen": "Reopened task"}[op]


# ---------------------------------------------------------------------- page CRUD

def upsert_record(store: Store, household_id: str, section: Any, record: Any) -> Result:
    """Create (no id) or replace (existing id) a record from a form."""
    if section not in SECTIONS:
        return refusal("unknown_section", "section")
    if not isinstance(record, dict):
        return refusal("not_object", "record")

    def change(doc: dict) -> Result:
        new = dict(record)
        existing = None
        if new.get("id"):
            existing = _find(doc, section, new["id"])
            if existing is None:
                return refusal("unknown_id", "id")
        else:
            new["id"] = next_id(doc, section)
        try:
            check_record(section, new)
        except SchemaError as error:
            return refusal(error.reason, error.field)
        if existing is not None:
            doc[section][doc[section].index(existing)] = new
        else:
            doc[section].append(new)
        return {"ok": True, "id": new["id"]}

    verb = "Saved" if isinstance(record, dict) and record.get("id") else "Added"
    return store.mutate(household_id, change, undo_label=f"{verb} {section[:-1] if section.endswith('s') else section}")


def delete_record(store: Store, household_id: str, section: Any, record_id: Any) -> Result:
    if section not in SECTIONS:
        return refusal("unknown_section", "section")

    def change(doc: dict) -> Result:
        record = _find(doc, section, record_id)
        if record is None:
            return refusal("unknown_id", "id")
        doc[section].remove(record)
        if section == "members":
            for linked in MEMBER_LINKED:
                doc[linked] = [r for r in doc[linked] if r.get("memberId") != record_id]
            for optional in MEMBER_OPTIONAL:
                for r in doc[optional]:
                    if r.get("memberId") == record_id:
                        r["memberId"] = None
        return {"ok": True, "id": record_id}

    return store.mutate(household_id, change, undo_label="Deleted")


def set_value(store: Store, household_id: str, name: Any, value: Any) -> Result:
    """Replace a value section (schoolTerms, bins, availability, pantry) or money.budgets."""
    def change(doc: dict) -> Result:
        if name in VALUE_SECTIONS:
            doc[name] = value
        elif name == "budgets":
            try:
                check_value(O(**{k: I(0, 10**8) for k in BUDGET_KEYS}).req(), value, "budgets")
            except SchemaError as error:
                return refusal(error.reason, error.field)
            doc["money"]["budgets"] = {k: v for k, v in value.items() if v is not None}
        else:
            return refusal("unknown_section", "name")
        return {"ok": True}

    return store.mutate(household_id, change, undo_label="Saved settings")


def set_category_override(store: Store, household_id: str, desc: Any, category: Any) -> Result:
    """HUB-LOGIC-006: the user's category for a payee (category None clears it)."""
    if not isinstance(desc, str) or not desc.strip():
        return refusal("required", "desc")
    if category is not None and category not in CATEGORIES:
        return refusal("bad_choice", "category")
    payee = money.normalise_payee(desc)
    if not payee:
        return refusal("bad_payee", "desc")

    def change(doc: dict) -> Result:
        overrides = doc["money"].setdefault("overrides", {})
        if category is None:
            overrides.pop(payee, None)
        else:
            overrides[payee] = category
        return {"ok": True, "payee": payee}

    return store.mutate(household_id, change, undo_label="Changed category")


def add_meter_reading(store: Store, household_id: str, reading: Any) -> Result:
    try:
        check_value(METER.req(), reading, "reading")
    except SchemaError as error:
        return refusal(error.reason, error.field)

    def change(doc: dict) -> Result:
        meters_ = doc["money"]["meters"]
        meters_[:] = [m for m in meters_ if not (m["kind"] == reading["kind"] and m["date"] == reading["date"])]
        meters_.append(dict(reading))
        meters_.sort(key=lambda m: (m["kind"], m["date"]))
        return {"ok": True}

    return store.mutate(household_id, change, undo_label="Added meter reading")


# ---------------------------------------------------------------------- CSV import

def import_transactions_csv(store: Store, household_id: str, text: Any) -> Result:
    """HUB-LOGIC-005 preview: parse and categorise; nothing is stored (the raw file never is)."""
    doc = _load(store, household_id)
    if doc is None:
        return refusal("no_household")
    parsed = money.parse_csv(text if isinstance(text, str) else "")
    if not parsed["ok"]:
        return parsed
    overrides = doc["money"].get("overrides") or {}
    txs = money.with_categories(parsed["transactions"], overrides)
    existing = {(t["date"], t["desc"], t["amountP"]) for t in doc["money"]["transactions"]}
    new = [t for t in txs if (t["date"], t["desc"], t["amountP"]) not in existing]
    return {"ok": True, "transactions": txs, "new": len(new), "duplicates": len(txs) - len(new),
            "skipped": parsed["skipped"]}


def save_transactions(store: Store, household_id: str, txs: Any) -> Result:
    """Save previewed transactions, skipping ones already stored. Not undoable (too large)."""
    try:
        check_value(L(TRANSACTION, MAX_TRANSACTIONS).req(), txs, "transactions")
    except SchemaError as error:
        return refusal(error.reason, error.field)

    def change(doc: dict) -> Result:
        stored = doc["money"]["transactions"]
        keys = {(t["date"], t["desc"], t["amountP"]) for t in stored}
        added = 0
        for tx in txs:
            key = (tx["date"], tx["desc"], tx["amountP"])
            if key not in keys:
                stored.append({"date": tx["date"], "desc": tx["desc"], "amountP": tx["amountP"]})
                keys.add(key)
                added += 1
        stored.sort(key=lambda t: t["date"])
        if len(stored) > MAX_TRANSACTIONS:
            del stored[:len(stored) - MAX_TRANSACTIONS]
        return {"ok": True, "added": added}

    return store.mutate(household_id, change)


def clear_transactions(store: Store, household_id: str) -> Result:
    def change(doc: dict) -> Result:
        doc["money"]["transactions"] = []
        return {"ok": True}
    return store.mutate(household_id, change)


def clear_receipt(store: Store, household_id: str) -> Result:
    def change(doc: dict) -> Result:
        doc["receipt"] = []
        return {"ok": True}
    return store.mutate(household_id, change)



# ---------------------------------------------------------------------- partners (Phase 4)

RECEIPT_LIMIT = 200          # HUB-PRIV-001


def partner_ids(kind: str | None = None) -> list[str]:
    """Partner ids from config; kind 'booking' or 'shop' filters (Paws is both)."""
    return [s["id"] for s in load_config()["sites"]
            if s["kind"] != "hub" and (kind is None or kind in s["kind"].split("+"))]


def partner_name(partner: str) -> str:
    return next((s["name"] for s in load_config()["sites"] if s["id"] == partner), partner)


def allowed_partners(store: Store, household_id: str) -> list[str]:
    doc = store.load(household_id)
    return list((doc or {}).get("allowedPartners") or [])


def set_partner_allowed(store: Store, household_id: str, partner: Any, allowed: Any) -> Result:
    """HUB-PRIV-004 / Settings "Allowed partners". Not undoable: it's a consent switch."""
    if partner not in partner_ids():
        return refusal("unknown_partner", "partner")
    if not isinstance(allowed, bool):
        return refusal("not_boolean", "allowed")

    def change(doc: dict) -> Result:
        current = [p for p in doc.get("allowedPartners") or [] if p != partner]
        doc["allowedPartners"] = current + [partner] if allowed else current
        return {"ok": True, "allowedPartners": doc["allowedPartners"]}
    return store.mutate(household_id, change)


def append_receipt(store: Store, household_id: str, entry: dict[str, Any]) -> Result:
    """HUB-PRIV-001: one entry per partner call or refusal; keeps the last 200."""
    clean = {k: v for k, v in entry.items() if v not in (None, "")}
    clean.setdefault("at", now_iso())
    clean.setdefault("partnerName", partner_name(clean.get("partner", "")))
    for key, limit in (("requestText", 200), ("responseText", 300), ("reason", 60)):
        if isinstance(clean.get(key), str):
            clean[key] = clean[key][:limit]

    def change(doc: dict) -> Result:
        doc["receipt"] = (doc["receipt"] + [clean])[-RECEIPT_LIMIT:]
        return {"ok": True}
    return store.mutate(household_id, change)


def log_booking(store: Store, household_id: str, watch: dict[str, Any], status: dict[str, Any]) -> Result:
    """ARC-HITL-003: a confirmed partner hold becomes a Hearth booking, with Undo.
    Stores the ref, partner, date and service only (ARC-PRIV-003). If the hold was for a
    check-up, marks it booked for that date. The receipt line is not part of the undo.
    A shop's hold status says kind "order": it is logged the same way, as "Ordered at",
    with the delivery date (T-504)."""
    partner, ref = watch["partner"], status.get("ref")
    verb = "Ordered" if status.get("kind") == "order" else "Booked"
    date_iso = status.get("dateIso") or watch.get("date_iso")
    summary = (status.get("summary") or watch["summary"])[:120]
    name = partner_name(partner)

    def change(doc: dict) -> Result:
        if any(b.get("ref") == ref and b["provider"] == partner for b in doc["bookings"]):
            return refusal("already_logged")
        booking = {"id": next_id(doc, "bookings"), "provider": partner, "ref": ref, "summary": summary,
                   "date": date_iso}
        doc["bookings"].append(booking)
        record = _find(doc, "checkups", watch.get("record_id") or "") if watch.get("record_id") else None
        if record is not None and date_iso:
            record["bookedFor"] = date_iso
        if status.get("childcare") and date_iso:
            # T-701: a holiday club place is childcare, so the briefing's holiday gap closes.
            doc["events"].append({"id": next_id(doc, "events"), "date": date_iso, "kind": "childcare",
                                  "title": f"{status.get('serviceName') or 'Childcare'} ({name})"[:80],
                                  "start": status.get("start"), "end": status.get("end"), "source": partner})
        doc["receipt"] =(doc["receipt"] + [{"at": now_iso(), "partner": partner, "partnerName": name,
                                             "outcome": "ok", "holdId": watch["hold_id"], "ref": ref,
                                             "responseText": f"{verb}: {summary}"[:300]}])[-RECEIPT_LIMIT:]
        return {"ok": True, "id": booking["id"]}
    return store.mutate(household_id, change, undo_label=f"{verb} at {name} ({ref})")
