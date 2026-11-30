"""Household document validation (HUB-DATA-001/002, HUB-DATA-003 import, HUB-ACT-005 fields).

A tiny declarative schema: each field is a Field(kind, ...) and each list section is a
record schema. Unknown keys are refused, so forms and imports cannot add fields that
HUB-DATA-002 forbids (NHS numbers, addresses, phone numbers, account numbers...).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from common.allergens import UK14
from hearth.logic.dates import WEEKDAYS, is_iso_date, is_month, is_time

SCHEMA_VERSION = 1
MAX_LIST = 500                  # records per section
MAX_TRANSACTIONS = 5000


class SchemaError(ValueError):
    def __init__(self, reason: str, field_path: str) -> None:
        super().__init__(f"{reason} at {field_path}")
        self.reason = reason
        self.field = field_path


@dataclass(frozen=True)
class Field:
    kind: str                         # str int bool date month time enum list obj any
    max: int = 80                     # str length, int max, list length
    min: int = 0
    values: tuple[str, ...] = ()      # enum
    item: "Field | None" = None       # list items
    fields: dict[str, "Field"] = field(default_factory=dict)  # obj
    required: bool = False
    nullable: bool = True

    def req(self) -> "Field":
        return Field(self.kind, self.max, self.min, self.values, self.item, self.fields,
                     True, False)


def S(max_len: int = 80, min_len: int = 0) -> Field:
    return Field("str", max=max_len, min=min_len)


def I(lo: int = 0, hi: int = 10**9) -> Field:
    return Field("int", min=lo, max=hi)


def E(*values: str) -> Field:
    return Field("enum", values=values)


def L(item: Field, max_len: int = 50) -> Field:
    return Field("list", item=item, max=max_len)


def O(**fields: Field) -> Field:
    return Field("obj", fields=fields)


DATE, MONTH, TIME, BOOL = Field("date"), Field("month"), Field("time"), Field("bool")
ID = S(40, 1).req()
WEEKDAY = E(*WEEKDAYS)
PENCE = I(-10**9, 10**9)

EVENT_KINDS = ("school", "kit", "payment", "appointment", "childcare", "club", "birthday", "other")
TIMELINE_KINDS = ("school", "kit", "payment", "appointment", "other")       # HUB-ACT-004
CHECKUP_KINDS = ("dental", "eye", "hearing", "gp_review", "vaccination", "other")
CATEGORIES = ("groceries", "subscriptions", "energy", "broadband", "mobile", "insurance",
              "transport", "eating_out", "childcare", "other")              # HUB-LOGIC-006
OCCASION_STATUS = ("idea", "chosen", "bought", "wrapped", "given")          # HUB-UI-005

# Each list section: record fields. `id` is required where present.
SECTIONS: dict[str, dict[str, Field]] = {
    "members": {
        "id": ID, "firstName": S(30, 1).req(), "role": E("adult", "child").req(),
        "birthYear": I(1900, 2100),
        "sizes": O(clothing=S(20), shoe=S(20), checked=DATE),
        "dietary": L(S(30), 10), "allergens": L(E(*UK14), 14),
    },
    "pets": {
        "id": ID, "name": S(30, 1).req(), "species": S(30), "food": S(80),
        "treatments": L(O(kind=S(30, 1).req(), intervalWeeks=I(1, 104).req(), last=DATE), 10),
        "vaccines": L(O(name=S(40, 1).req(), due=DATE.req()), 10),
    },
    "checkups": {
        "id": ID, "memberId": S(40).req(), "kind": E(*CHECKUP_KINDS).req(),
        "intervalMonths": I(1, 120).req(), "lastDone": DATE, "bookedFor": DATE, "provider": S(40),
    },
    "vehicles": {"id": ID, "label": S(40, 1).req(), "motDue": DATE, "serviceDue": DATE, "taxDue": DATE},
    "home": {"id": ID, "kind": S(40, 1).req(), "intervalMonths": I(1, 120).req(),
             "lastDone": DATE, "provider": S(40)},
    "renewals": {"id": ID, "kind": S(40, 1).req(), "provider": S(60), "endDate": DATE.req(),
                 "annualP": I(0, 10**8), "lastYearP": I(0, 10**8)},
    "documents": {"id": ID, "memberId": S(40), "kind": E("passport", "driving_licence", "ehic_ghic",
                                                         "railcard", "other").req(),
                  "expires": MONTH.req()},
    "schemes": {"id": ID, "name": S(60, 1).req(), "next": DATE.req(), "intervalMonths": I(1, 60)},
    "events": {
        "id": ID, "date": DATE.req(), "start": TIME, "end": TIME, "title": S(80, 1).req(),
        "memberId": S(40), "kind": E(*EVENT_KINDS), "source": S(30),
        "recurring": E("weekly"), "amountP": I(0, 10**7),
    },
    "tasks": {"id": ID, "title": S(80, 1).req(), "due": DATE, "memberId": S(40),
              "status": E("open", "done").req(), "source": S(30), "amountP": I(0, 10**7)},
    "clubs": {"id": ID, "memberId": S(40).req(), "title": S(60, 1).req(), "weekday": WEEKDAY.req(),
              "start": TIME.req(), "end": TIME.req(), "kit": S(40)},
    "chores": {"id": ID, "memberId": S(40).req(), "title": S(60, 1).req(), "valueP": I(0, 10000),
               "doneDates": L(DATE, 400)},
    "medicines": {"id": ID, "memberId": S(40), "label": S(60, 1).req(), "times": L(TIME, 8),
                  "from": DATE.req(), "to": DATE.req()},
    "occasions": {"id": ID, "kind": E("birthday", "anniversary", "christmas", "other").req(),
                  "who": S(40, 1).req(), "date": DATE.req(), "budgetP": I(0, 10**7),
                  "ideas": L(S(80), 20), "status": E(*OCCASION_STATUS).req()},
    "trips": {"id": ID, "title": S(60, 1).req(), "from": DATE.req(), "to": DATE.req(),
              "packing": L(O(item=S(60, 1).req(), memberId=S(40), packed=BOOL), 200)},
    "bookings": {"id": ID, "provider": S(40).req(), "ref": S(40), "summary": S(120).req(),
                 "date": DATE},
}

# Sections without ids, replaced as a whole (settings-like).
VALUE_SECTIONS: dict[str, Field] = {
    "schoolTerms": L(O(kind=E("inset", "half_term", "holiday").req(), date=DATE, **{"from": DATE},
                       to=DATE), 60),
    "bins": L(O(kind=S(30, 1).req(), weekday=WEEKDAY.req(), everyWeeks=I(1, 8).req(),
                anchor=DATE.req()), 10),
    "availability": L(O(weekday=WEEKDAY.req(), **{"from": TIME.req()}, to=TIME.req()), 30),
    "pantry": L(S(40, 1), 100),
}

TRANSACTION = O(date=DATE.req(), desc=S(80, 1).req(), amountP=PENCE.req(), category=E(*CATEGORIES))
METER = O(kind=E("electricity", "gas", "water").req(), date=DATE.req(), reading=I(0, 10**9).req())
BUDGET_KEYS = ("weeklySpendP",) + tuple(
    "weekly" + "".join(part.title() for part in c.split("_")) + "P" for c in CATEGORIES)
MONEY = O(
    budgets=Field("obj", fields={key: I(0, 10**8) for key in BUDGET_KEYS}),
    transactions=L(TRANSACTION, MAX_TRANSACTIONS),
    meters=L(METER, 500),
    overrides=Field("map", item=E(*CATEGORIES), max=200),   # normalised payee -> category
)
RECEIPT_ENTRY = O(at=S(40).req(), partner=S(40).req(), partnerName=S(80), requestText=S(200),
                  outcome=E("ok", "refused", "unknown").req(), reason=S(60), holdId=S(60),
                  ref=S(40), responseText=S(300), turn=S(40))      # T-402: response summary, chat turn
ALLOWED_PARTNERS = L(S(40, 1), 20)                                 # HUB-PRIV-004 (ids checked in ops)
UNDO_ENTRY = Field("any")


def empty_doc() -> dict[str, Any]:
    doc: dict[str, Any] = {"schema": SCHEMA_VERSION, "version": 0}
    for name in SECTIONS:
        doc[name] = []
    for name in VALUE_SECTIONS:
        doc[name] = []
    doc["money"] = {"budgets": {}, "transactions": [], "meters": [], "overrides": {}}
    doc["receipt"] = []
    doc["allowedPartners"] = []
    doc["undo"] = []
    return doc


TOP_LEVEL = {"schema", "version", "money", "receipt", "allowedPartners", "undo", *SECTIONS, *VALUE_SECTIONS}


def check_value(spec: Field, value: Any, path: str) -> None:
    if value is None:
        if spec.required or not spec.nullable:
            raise SchemaError("required", path)
        return
    kind = spec.kind
    if kind == "any":
        return
    if kind == "str":
        if not isinstance(value, str):
            raise SchemaError("not_text", path)
        if len(value) > spec.max:
            raise SchemaError("too_long", path)
        if len(value.strip()) < spec.min:
            raise SchemaError("required", path)
    elif kind == "int":
        if not isinstance(value, int) or isinstance(value, bool):
            raise SchemaError("not_integer", path)
        if not spec.min <= value <= spec.max:
            raise SchemaError("out_of_range", path)
    elif kind == "bool":
        if not isinstance(value, bool):
            raise SchemaError("not_boolean", path)
    elif kind == "date":
        if not is_iso_date(value):
            raise SchemaError("bad_date", path)
    elif kind == "month":
        if not is_month(value):
            raise SchemaError("bad_month", path)
    elif kind == "time":
        if not is_time(value):
            raise SchemaError("bad_time", path)
    elif kind == "enum":
        if value not in spec.values:
            raise SchemaError("bad_choice", path)
    elif kind == "list":
        if not isinstance(value, list):
            raise SchemaError("not_list", path)
        if len(value) > spec.max:
            raise SchemaError("too_many", path)
        for index, item in enumerate(value):
            check_value(spec.item, item, f"{path}[{index}]")
    elif kind == "map":
        if not isinstance(value, dict):
            raise SchemaError("not_object", path)
        if len(value) > spec.max:
            raise SchemaError("too_many", path)
        for key, item in value.items():
            if not isinstance(key, str) or len(key) > 80:
                raise SchemaError("bad_key", path)
            check_value(spec.item, item, f"{path}.{key}")
    elif kind == "obj":
        check_object(spec.fields, value, path)
    else:  # pragma: no cover
        raise AssertionError(kind)


def check_object(fields: dict[str, Field], value: Any, path: str) -> None:
    if not isinstance(value, dict):
        raise SchemaError("not_object", path)
    for key in value:
        if key not in fields:
            raise SchemaError("unknown_field", f"{path}.{key}" if path else key)
    for key, spec in fields.items():
        check_value(spec, value.get(key), f"{path}.{key}" if path else key)


def check_record(section: str, record: Any) -> None:
    check_object(SECTIONS[section], record, section)


def validate_doc(doc: Any) -> None:
    """Raise SchemaError unless doc is a valid household document (HUB-DATA-001)."""
    if not isinstance(doc, dict):
        raise SchemaError("not_object", "")
    for key in doc:
        if key not in TOP_LEVEL:
            raise SchemaError("unknown_field", key)
    if doc.get("schema") != SCHEMA_VERSION:
        raise SchemaError("bad_schema_version", "schema")
    check_value(I(0, 10**12).req(), doc.get("version"), "version")
    for name, fields in SECTIONS.items():
        records = doc.get(name)
        if not isinstance(records, list):
            raise SchemaError("not_list", name)
        if len(records) > MAX_LIST:
            raise SchemaError("too_many", name)
        seen: set[str] = set()
        for index, record in enumerate(records):
            check_object(fields, record, f"{name}[{index}]")
            if record["id"] in seen:
                raise SchemaError("duplicate_id", f"{name}[{index}].id")
            seen.add(record["id"])
    for name, spec in VALUE_SECTIONS.items():
        check_value(spec.req(), doc.get(name), name)
    check_value(MONEY.req(), doc.get("money"), "money")
    check_value(L(RECEIPT_ENTRY, 200).req(), doc.get("receipt"), "receipt")
    check_value(ALLOWED_PARTNERS, doc.get("allowedPartners"), "allowedPartners")   # optional: older exports
    check_value(L(UNDO_ENTRY, 20).req(), doc.get("undo"), "undo")
    _check_refs(doc)


def _check_refs(doc: dict) -> None:
    members = {m["id"] for m in doc["members"]}
    for name in ("checkups", "documents", "events", "tasks", "clubs", "chores", "medicines"):
        for index, record in enumerate(doc[name]):
            member = record.get("memberId")
            if member is not None and member not in members:
                raise SchemaError("unknown_member", f"{name}[{index}].memberId")
    for index, term in enumerate(doc["schoolTerms"]):
        if term["kind"] == "inset" and not term.get("date"):
            raise SchemaError("required", f"schoolTerms[{index}].date")
        if term["kind"] != "inset" and not (term.get("from") and term.get("to")):
            raise SchemaError("required", f"schoolTerms[{index}].from")
    for index, slot in enumerate(doc["availability"]):
        if slot["from"] >= slot["to"]:
            raise SchemaError("end_before_start", f"availability[{index}].to")
    for name in ("clubs",):
        for index, record in enumerate(doc[name]):
            if record["start"] >= record["end"]:
                raise SchemaError("end_before_start", f"{name}[{index}].end")
    for index, event in enumerate(doc["events"]):
        if event.get("end") and (not event.get("start") or event["end"] <= event["start"]):
            raise SchemaError("end_before_start", f"events[{index}].end")
    for name, a, b in (("trips", "from", "to"), ("medicines", "from", "to")):
        for index, record in enumerate(doc[name]):
            if record[b] < record[a]:
                raise SchemaError("end_before_start", f"{name}[{index}].{b}")
