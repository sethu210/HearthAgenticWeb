"""Today's briefing (HUB-LOGIC-001).

Thresholds (days from today, inclusive):
  check-ups      overdue when lastDone + interval < today and not booked
  renewals       0..30 ending
  MOT/service/tax, vaccines   ≤ 30 (overdue when past)
  home maintenance            due date ≤ 30 (overdue when past)
  pet treatments ≤ 7 (overdue when past)
  documents      expiry month-end ≤ today + 6 months (overdue when past)
  schemes        ≤ 14 (overdue when past)
  sizes          children, not checked in > 180 days
  events         today and tomorrow; open tasks due tomorrow or earlier
  bins           collection tomorrow
  holiday gaps   INSET / half-term weekdays within 14 days with no childcare event
  occasions      ≤ 21, not yet given
  subscriptions  price rises and duplicates (HUB-LOGIC-007)
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from hearth.logic.dates import add_months, date_range, label, month_end, parse_date, short_label
from hearth.logic.feed import bins_on, closure_on, events_on
from hearth.logic.money import recurring

SEVERITY_ORDER = {"overdue": 0, "soon": 1, "info": 2}
CHECKUP_NAMES = {"dental": "dental check-up", "eye": "eye test", "hearing": "hearing check",
                 "gp_review": "GP review", "vaccination": "vaccination", "other": "check-up"}
KIND_NAMES = {"motDue": "MOT", "serviceDue": "service", "taxDue": "car tax"}


def _item(severity: str, kind: str, title: str, due: date, **extra: Any) -> dict[str, Any]:
    item = {"severity": severity, "kind": kind, "title": title,
            "dueIso": due.isoformat(), "dueLabel": label(due)}
    item.update({k: v for k, v in extra.items() if v is not None})
    return item


def _due_severity(due: date, today: date, window: int) -> str | None:
    if due < today:
        return "overdue"
    if (due - today).days <= window:
        return "soon"
    return None


def _names(state: dict) -> dict[str, str]:
    return {m["id"]: m["firstName"] for m in state.get("members", [])}


def _possessive(name: str | None) -> str:
    if not name:
        return "Family"
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def briefing(state: dict, today: date) -> list[dict[str, Any]]:
    names = _names(state)
    items: list[dict[str, Any]] = []
    tomorrow = today + timedelta(days=1)

    for checkup in state.get("checkups", []):
        booked = checkup.get("bookedFor")
        if booked and booked >= today.isoformat():
            continue
        last = checkup.get("lastDone")
        due = add_months(parse_date(last), checkup["intervalMonths"]) if last else today
        if due < today or not last:
            who = names.get(checkup["memberId"])
            what = CHECKUP_NAMES.get(checkup["kind"], "check-up")
            items.append(_item("overdue", "checkup", f"{_possessive(who)} {what} is overdue", due,
                               memberId=checkup["memberId"], id=checkup["id"], action={
                                   "label": "Ask assistant to book",
                                   "ask": f"Book a {what} for {who} after school in the next two weeks."}))

    for renewal in state.get("renewals", []):
        end = parse_date(renewal["endDate"])
        days = (end - today).days
        if 0 <= days <= 30:
            title = f"{renewal['kind'].replace('_', ' ').capitalize()} renews in {days} days"
            items.append(_item("soon", "renewal", title, end, id=renewal["id"]))

    for vehicle in state.get("vehicles", []):
        for key, name in KIND_NAMES.items():
            if not vehicle.get(key):
                continue
            due = parse_date(vehicle[key])
            severity = _due_severity(due, today, 30)
            if severity:
                verb = "was due" if severity == "overdue" else "due"
                items.append(_item(severity, "vehicle", f"{vehicle['label']}: {name} {verb} {short_label(due)}",
                                   due, id=vehicle["id"]))

    for job in state.get("home", []):
        last = job.get("lastDone")
        due = add_months(parse_date(last), job["intervalMonths"]) if last else today
        severity = _due_severity(due, today, 30)
        if severity:
            items.append(_item(severity, "home", f"{job['kind'].replace('_', ' ').capitalize()} due",
                               due, id=job["id"]))

    for pet in state.get("pets", []):
        for treatment in pet.get("treatments") or []:
            if not treatment.get("last"):
                continue
            due = parse_date(treatment["last"]) + timedelta(weeks=treatment["intervalWeeks"])
            severity = _due_severity(due, today, 7)
            if severity:
                items.append(_item(severity, "pet", f"{pet['name']}: {treatment['kind']} treatment due",
                                   due, id=pet["id"]))
        for vaccine in pet.get("vaccines") or []:
            due = parse_date(vaccine["due"])
            severity = _due_severity(due, today, 30)
            if severity:
                items.append(_item(severity, "pet", f"{pet['name']}: {vaccine['name']} vaccine due",
                                   due, id=pet["id"]))

    six_months = add_months(today, 6)
    for document in state.get("documents", []):
        expires = month_end(document["expires"])
        if expires <= six_months:
            severity = "overdue" if expires < today else "soon"
            who = names.get(document.get("memberId"))
            what = document["kind"].replace("_", " ")
            verb = "expired" if severity == "overdue" else "expires"
            items.append(_item(severity, "document", f"{_possessive(who)} {what} {verb} {expires:%b %Y}",
                               expires, memberId=document.get("memberId"), id=document["id"]))

    for scheme in state.get("schemes", []):
        due = parse_date(scheme["next"])
        severity = _due_severity(due, today, 14)
        if severity:
            items.append(_item(severity, "scheme", f"{scheme['name']} due", due, id=scheme["id"]))

    for member in state.get("members", []):
        if member["role"] != "child":
            continue
        checked = (member.get("sizes") or {}).get("checked")
        if not checked or (today - parse_date(checked)).days > 180:
            items.append(_item("info", "sizes", f"Check {_possessive(member['firstName'])} sizes",
                               today, memberId=member["id"], id=member["id"]))

    for day, when in ((today, "Today"), (tomorrow, "Tomorrow")):
        for event in events_on(state, day):
            time = f" {event['start']}" if event.get("start") else ""
            items.append(_item("soon" if day == today else "info", "event",
                               f"{when}{time}: {event['title']}", day,
                               memberId=event.get("memberId"), id=event["id"]))

    for task in state.get("tasks", []):
        if task["status"] != "open" or not task.get("due"):
            continue
        due = parse_date(task["due"])
        if due <= tomorrow:
            severity = "overdue" if due < today else "soon"
            items.append(_item(severity, "task", task["title"], due, memberId=task.get("memberId"),
                               id=task["id"], action={"label": "Mark done", "op": "task_done",
                                                      "id": task["id"]}))

    for bin_ in bins_on(state, tomorrow):
        items.append(_item("info", "bins", f"{bin_['kind'].capitalize()} bin out tonight", tomorrow))

    items.extend(_holiday_gaps(state, today))

    for occasion in state.get("occasions", []):
        day = parse_date(occasion["date"])
        if occasion["status"] != "given" and 0 <= (day - today).days <= 21:
            items.append(_item("soon", "occasion",
                               f"{_possessive(occasion['who'])} {occasion['kind']} on {short_label(day)}",
                               day, id=occasion["id"]))

    groups: dict[str, list[dict]] = {}
    for finding in recurring(state.get("money", {}).get("transactions", []),
                             state.get("money", {}).get("overrides")):
        last = parse_date(finding["lastIso"])
        if finding["priceRise"]:
            items.append(_item("info", "subscription",
                               f"{finding['payee'].title()} went up from {finding['prevLabel']} "
                               f"to {finding['lastLabel']}", last))
        if finding["duplicates"]:
            groups.setdefault(finding["group"], []).append(finding)
    for group, findings in sorted(groups.items()):
        payees = ", ".join(sorted(f["payee"].title() for f in findings))
        last = max(parse_date(f["lastIso"]) for f in findings)
        items.append(_item("info", "subscription", f"{len(findings)} {group} subscriptions: {payees}",
                           last, action={"label": "Ask assistant",
                                         "ask": "Which subscriptions could I cancel?"}))

    items.sort(key=lambda i: (SEVERITY_ORDER[i["severity"]], i["dueIso"], i["title"]))
    return items


def _holiday_gaps(state: dict, today: date) -> list[dict[str, Any]]:
    """One item per closure (INSET day or half term) with weekdays lacking a childcare event."""
    if not any(m["role"] == "child" for m in state.get("members", [])):
        return []
    gaps: dict[int, list[date]] = {}
    terms: dict[int, dict] = {}
    for day in date_range(today, 15):
        if day.weekday() >= 5:
            continue
        term = closure_on(state, day)
        if not term or term["kind"] == "holiday":
            continue
        has_childcare = any(e.get("kind") == "childcare" for e in events_on(state, day))
        if not has_childcare:
            gaps.setdefault(id(term), []).append(day)
            terms[id(term)] = term
    out = []
    for key, days in gaps.items():
        term = terms[key]
        name = "INSET day" if term["kind"] == "inset" else "Half term"
        title = (f"No childcare booked for {name} {short_label(days[0])}" if len(days) == 1
                 else f"No childcare booked for {len(days)} days of {name.lower()} from {short_label(days[0])}")
        out.append(_item("soon", "holiday_gap", title, days[0], action={
            "label": "Ask assistant",
            "ask": f"Find a holiday club or childcare for {name} on {label(days[0])}."}))
    return out
