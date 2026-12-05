"""HUB-DATA-001..004, HUB-OPS-001..003, ARC-PRIV-001: store, seed, operations, undo."""

import copy
import json
import sqlite3
from datetime import date, timedelta

import pytest

from hearth import ops
from hearth.logic.briefing import briefing
from hearth.schema import SchemaError, empty_doc, validate_doc
from hearth.seed import seed
from tests.hearth.conftest import TODAY, family

H = "default"


def without_version(doc):
    doc = copy.deepcopy(doc)
    doc.pop("version")
    return doc


def stored(store):
    return store.load(H)


# ------------------------------------------------------------------ HUB-DATA-001 / 003

def test_hub_data_001_sqlite_table_and_round_trip(store):
    assert ops.load_demo(store, H, TODAY) == {"ok": True, "version": 0}
    with sqlite3.connect(store.path) as db:
        doc_text, version = db.execute("SELECT doc, version FROM household WHERE id = 'default'").fetchone()
    assert version == 0 and json.loads(doc_text)["members"][0]["firstName"] == "Maya"
    exported = ops.export_doc(store, H)["doc"]
    assert ops.delete_all(store, H) == {"ok": True}
    assert ops.import_doc(store, H, exported)["ok"]
    assert without_version(stored(store)) == without_version(exported)


def test_hub_data_003_import_refuses_invalid_with_reason(store):
    ops.start_empty(store, H)
    bad = empty_doc()
    bad["members"] = [{"id": "m1", "firstName": "A", "role": "child", "nhsNumber": "123"}]
    assert ops.import_doc(store, H, bad) == {"ok": False, "reason": "unknown_field",
                                             "field": "members[0].nhsNumber"}
    assert ops.import_doc(store, H, {"schema": 2})["reason"] == "bad_schema_version"
    assert ops.import_doc(store, H, {**empty_doc(), "pets": "x"})["reason"] == "not_list"
    assert ops.import_doc(store, H, "nope")["reason"] == "not_object"
    assert stored(store)["members"] == []                      # unchanged


@pytest.mark.parametrize("record", [
    {"id": "m1", "firstName": "A", "role": "child", "address": "1 Road"},
    {"id": "m1", "firstName": "A", "role": "child", "dateOfBirth": "2019-03-01"},
    {"id": "m1", "firstName": "A", "role": "child", "phone": "07700900000"},
    {"id": "m1", "firstName": "A", "role": "child", "school": "Some Primary"},
])
def test_hub_data_002_forbidden_fields_refused(record):
    doc = empty_doc()
    doc["members"] = [record]
    with pytest.raises(SchemaError) as error:
        validate_doc(doc)
    assert error.value.reason == "unknown_field"


def test_hub_data_003_delete_all_removes_row_receipt_and_digests(store):
    ops.load_demo(store, H, TODAY)
    store.add_digest(H, "Morning digest")
    ops.delete_all(store, H)
    with sqlite3.connect(store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM household").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM digests").fetchone() == (0,)
    assert ops.get_state(store, H) == {"ok": True, "state": None}


def test_hub_data_003_version_keeps_increasing_across_replace(store):
    ops.start_empty(store, H)
    ops.upsert_record(store, H, "pets", {"name": "Biscuit"})
    assert ops.load_demo(store, H, TODAY)["version"] == 2


# ------------------------------------------------------------------ HUB-DATA-004 (T-102)

@pytest.mark.parametrize("today", [date(2026, 11, 28), date(2027, 2, 28), date(2027, 3, 29),
                                   date(2027, 7, 4), date(2028, 2, 29), date(2027, 12, 31)])
def test_hub_data_004_seed_relative_to_any_today(today):
    doc = seed(today)
    validate_doc(doc)
    items = briefing(doc, today)
    severities = {i["severity"] for i in items}
    assert "overdue" in severities and "soon" in severities
    assert any(i["kind"] == "holiday_gap" for i in items)
    assert any(i["kind"] == "renewal" for i in items)
    names = {m["firstName"]: m for m in doc["members"]}
    assert set(names) == {"Sam", "Alex", "Maya", "Leo"} and doc["pets"][0]["name"] == "Biscuit"
    from hearth.logic.dates import age_on
    assert age_on(names["Maya"]["birthYear"], today) == 7
    assert age_on(names["Leo"]["birthYear"], today) == 4


def test_hub_data_004_school_events_avoid_closures():
    # Found in the T-205 live run: on Tue 1 Dec the non-uniform day landed on the INSET day.
    from common.demo_calendar import school_closures
    for offset in range(14):
        today = date(2026, 11, 23) + timedelta(days=offset)
        doc = seed(today)
        closed = school_closures(today)
        school = [e for e in doc["events"] if e["source"] == "school_letter"]
        assert school and all(e["date"] not in closed for e in school), (today, school)


# ------------------------------------------------------------------ HUB-OPS-001

def test_hub_ops_001_refusal_changes_nothing(store):
    ops.load_demo(store, H, TODAY)
    before = stored(store)
    result = ops.upsert_record(store, H, "events", {"date": "04/12/2026", "title": "x"})
    assert result == {"ok": False, "reason": "bad_date", "field": "events.date"}
    assert stored(store) == before


def test_hub_ops_001_version_increments(store):
    ops.start_empty(store, H)
    first = ops.upsert_record(store, H, "pets", {"name": "Biscuit", "species": "dog"})
    assert first["ok"] and first["version"] == 1 and first["id"] == "p1"
    second = ops.upsert_record(store, H, "pets", {"id": "p1", "name": "Biscuit", "species": "cat"})
    assert second["version"] == 2 and stored(store)["pets"][0]["species"] == "cat"
    assert ops.upsert_record(store, H, "pets", {"id": "p9", "name": "X"})["reason"] == "unknown_id"


def test_hub_ops_001_no_household(store):
    assert ops.upsert_record(store, H, "pets", {"name": "B"}) == {"ok": False, "reason": "no_household"}
    assert ops.get_overview(store, H)["reason"] == "no_household"
    assert ops.get_overview(store, "")["reason"] == "no_household"


def test_hub_ops_001_member_delete_cascades(store):
    ops.load_demo(store, H, TODAY)
    ops.delete_record(store, H, "members", "m1")
    doc = stored(store)
    assert all(c["memberId"] != "m1" for c in doc["checkups"] + doc["clubs"] + doc["chores"])
    assert all(e.get("memberId") != "m1" for e in doc["events"])


# ------------------------------------------------------------------ HUB-OPS-002 reads

def test_hub_ops_002_reads_leave_document_unchanged(store):
    ops.load_demo(store, H, TODAY)
    before = stored(store)
    ops.get_overview(store, H, TODAY)
    for section in ops.GET_RECORDS_SECTIONS:
        assert ops.get_records(store, H, section, TODAY)["ok"], section
    ops.find_free_slots(store, H, {"memberId": "m1", "candidates": [
        {"date": TODAY.isoformat(), "start": "15:30", "end": "15:45"}]}, TODAY)
    ops.today_view(store, H, TODAY)
    ops.agenda_view(store, H, None, 14, TODAY)
    ops.money_view(store, H, TODAY)
    ops.ics_export(store, H, TODAY)
    ops.import_transactions_csv(store, H, "Date,Description,Amount\n20/11/2026,X,-1.00\n")
    assert stored(store) == before


def test_hub_ops_002_overview_and_money_summary_have_no_transactions(store):
    ops.load_demo(store, H, TODAY)
    one_offs = {t["desc"] for t in stored(store)["money"]["transactions"]
                if t["desc"] in ("GREGGS", "UBER EATS", "HARROWMERE LARDER")}
    assert one_offs
    overview = json.dumps(ops.get_overview(store, H, TODAY))
    summary = json.dumps(ops.get_records(store, H, "money_summary", TODAY))
    for desc in one_offs | {"TESCO STORES"}:
        assert desc not in overview and desc not in summary
    assert "transactions" not in ops.get_overview(store, H, TODAY)


def test_hub_ops_002_overview_shape(store):
    ops.load_demo(store, H, TODAY)
    overview = ops.get_overview(store, H, TODAY)
    assert overview["today"] == {"iso": "2026-11-26", "label": "Thu 26 Nov 2026"}
    assert {m["firstName"]: m["age"] for m in overview["members"]}["Maya"] == 7
    assert len(overview["briefing"]) <= 15
    assert overview["budgets"]["weeklyGroceriesP"] == "£90.00"


def test_hub_ops_002_get_records_unknown_section(store):
    ops.start_empty(store, H)
    assert ops.get_records(store, H, "transactions")["reason"] == "unknown_section"


def test_hub_ops_002_find_free_slots_refusals(store):
    ops.load_demo(store, H, TODAY)
    slot = {"date": TODAY.isoformat(), "start": "15:30", "end": "15:45"}
    assert ops.find_free_slots(store, H, {"memberId": "m9", "candidates": [slot]})["reason"] == "unknown_member"
    assert ops.find_free_slots(store, H, {"memberId": "m1", "candidates": []})["reason"] == "bad_candidates"
    assert ops.find_free_slots(store, H, {"memberId": "m1", "candidates": [slot] * 31})["reason"] == "bad_candidates"


def test_hub_ops_002_csv_preview_then_save_dedupes(store):
    ops.start_empty(store, H)
    csv_text = "Date,Description,Amount\n20/11/2026,NETFLIX.COM,-12.99\n21/11/2026,TESCO,-40.00\n"
    preview = ops.import_transactions_csv(store, H, csv_text)
    assert preview["new"] == 2 and preview["transactions"][0]["category"] == "subscriptions"
    assert stored(store)["money"]["transactions"] == []                  # preview stores nothing
    assert ops.save_transactions(store, H, preview["transactions"])["added"] == 2
    assert ops.import_transactions_csv(store, H, csv_text)["duplicates"] == 2
    assert ops.save_transactions(store, H, preview["transactions"])["added"] == 0
    assert set(stored(store)["money"]["transactions"][0]) == {"date", "desc", "amountP"}


# ------------------------------------------------------------------ HUB-OPS-003 undo

ITEMS = [{"type": "event", "title": "Non-uniform day (£1)", "date": "2026-12-04", "start": "08:45",
          "memberId": "m1", "kind": "payment", "amountP": 100},
         {"type": "task", "title": "Return consent slip", "date": "2026-12-02", "memberId": "m1"},
         {"type": "event", "title": "INSET day", "date": "2026-12-07", "kind": "school"}]


def test_hub_ops_003_add_timeline_items_undo_deep_equal(store):
    ops.load_demo(store, H, TODAY)
    before = stored(store)
    result = ops.add_timeline_items(store, H, ITEMS)
    assert result["ok"] and len(result["added"]) == 3 and result["undoId"]
    doc = stored(store)
    assert doc["undo"][-1]["label"] == "Added 3 items"
    assert ops.undo(store, H, result["undoId"])["ok"]
    assert without_version(stored(store)) == without_version(before)


def test_hub_ops_003_update_record_undo_deep_equal(store):
    ops.load_demo(store, H, TODAY)
    before = stored(store)
    result = ops.update_record(store, H, {"op": "checkup_booked", "id": "c1",
                                          "fields": {"date": "2026-12-10"}}, TODAY)
    assert result["ok"] and stored(store)["checkups"][0]["bookedFor"] == "2026-12-10"
    ops.undo(store, H, result["undoId"])
    assert without_version(stored(store)) == without_version(before)


def test_hub_ops_003_undo_refused_when_changed_since(store):
    ops.load_demo(store, H, TODAY)
    added = ops.add_timeline_items(store, H, ITEMS[:1])
    event_id = added["added"][0]
    record = next(e for e in stored(store)["events"] if e["id"] == event_id)
    ops.upsert_record(store, H, "events", {**record, "title": "Edited by parent"})
    assert ops.undo(store, H, added["undoId"])["reason"] == "changed_since"
    assert ops.undo(store, H, "u999")["reason"] == "unknown_undo"


def test_hub_ops_003_undo_restores_deleted_record_in_place(store):
    ops.load_demo(store, H, TODAY)
    before = stored(store)
    result = ops.delete_record(store, H, "events", "e3")
    ops.undo(store, H, result["undoId"])
    assert without_version(stored(store)) == without_version(before)


def test_hub_ops_003_undo_list_capped(store):
    ops.start_empty(store, H)
    for i in range(25):
        ops.upsert_record(store, H, "pets", {"name": f"Pet {i}"})
    assert len(stored(store)["undo"]) == 20


# ------------------------------------------------------------------ HUB-ACT-004/005 validation

@pytest.mark.parametrize("items, reason", [
    ([], "bad_items"),
    ([ITEMS[0]] * 21, "bad_items"),
    ([{**ITEMS[0], "title": "x" * 81}], "bad_title"),
    ([{**ITEMS[0], "date": "4 Dec"}], "bad_date"),
    ([{**ITEMS[0], "memberId": "m9"}], "unknown_member"),
    ([{**ITEMS[0], "kind": "party"}], "bad_choice"),
    ([{**ITEMS[0], "nhs": "1"}], "unknown_field"),
    ([ITEMS[0], {**ITEMS[1], "start": "9am"}], "bad_time"),
])
def test_hub_act_004_refusals_change_nothing(store, items, reason):
    ops.load_demo(store, H, TODAY)
    before = stored(store)
    assert ops.add_timeline_items(store, H, items)["reason"] == reason
    assert stored(store) == before


@pytest.mark.parametrize("args, reason", [
    ({"op": "delete_everything", "id": "c1"}, "unknown_op"),
    ({"op": "checkup_done", "id": "c99"}, "unknown_id"),
    ({"op": "checkup_done", "id": "c1", "fields": {"lastDone": "2026-01-01"}}, "unknown_field"),
    ({"op": "checkup_booked", "id": "c1", "fields": {}}, "required"),
    ({"op": "occasion_update", "id": "o1", "fields": {"status": "lost"}}, "bad_choice"),
    ({"op": "add_booking", "id": "not_a_partner", "fields": {"ref": "X", "summary": "Y"}}, "unknown_id"),
    ({"op": "task_done", "id": "t1"}, "unknown_op"),             # page-only op
])
def test_hub_act_005_refusals_change_nothing(store, args, reason):
    ops.load_demo(store, H, TODAY)
    before = stored(store)
    assert ops.update_record(store, H, args, TODAY)["reason"] == reason
    assert stored(store) == before


def test_hub_act_005_ops_apply(store):
    ops.load_demo(store, H, TODAY)
    ops.update_record(store, H, {"op": "checkup_done", "id": "c1"}, TODAY)
    ops.update_record(store, H, {"op": "size_update", "id": "m2", "fields": {"shoe": "UK 11"}}, TODAY)
    ops.update_record(store, H, {"op": "add_booking", "id": "dental",
                                 "fields": {"ref": "HFD-4821", "summary": "Check-up, Thu 10 Dec 16:15",
                                            "date": "2026-12-10"}}, TODAY)
    ops.update_record(store, H, {"op": "chore_done", "id": "ch2"}, TODAY)
    ops.update_record(store, H, {"op": "task_done", "id": "t1"}, TODAY, page=True)
    doc = stored(store)
    assert doc["checkups"][0]["lastDone"] == TODAY.isoformat()
    assert doc["members"][1]["sizes"] == {"clothing": "4-5", "shoe": "UK 11", "checked": TODAY.isoformat()}
    assert doc["bookings"][0]["ref"] == "HFD-4821"
    assert TODAY.isoformat() in doc["chores"][1]["doneDates"]
    assert doc["tasks"][0]["status"] == "done"


def test_hub_ops_ics_export_counts_dated_items(store):
    ops.load_demo(store, H, TODAY)
    result = ops.ics_export(store, H, TODAY)
    assert result["count"] > 10 and "UID:o1@hearth" in result["ics"]
    future = (TODAY + timedelta(days=400)).isoformat()
    assert future.replace("-", "") not in result["ics"]


def test_hub_data_004_demo_letter_has_new_items_on_free_school_days():
    import re as _re
    from datetime import date as _date, datetime as _dt, timedelta as _td
    from hearth.seed import demo_letter, seed
    for offset in range(0, 40):
        today = _date(2026, 11, 20) + _td(days=offset)
        letter = demo_letter(today)
        doc = seed(today)
        days = [_dt.strptime(f"{m} {today.year}", "%A %d %B %Y").date()
                for m in _re.findall(r"(\w+day \d+ \w+)", letter)]
        days = [d if d >= today else d.replace(year=today.year + 1) for d in days]
        assert len(set(days)) == 3, letter
        busy = {e["date"] for e in doc["events"]} | {t.get("date") for t in doc["schoolTerms"]}
        for day in days:
            assert day > today and day.weekday() < 5 and day.isoformat() not in busy, (today, day)
        titles = " ".join(e["title"] for e in doc["events"]).lower() + " ".join(t["title"] for t in doc["tasks"]).lower()
        for item in ("assembly", "library", "bake sale"):
            assert item in letter and item not in titles, item


def test_hub_data_004_seed_titles_do_not_repeat_the_member_name():
    """T-806: the calendar puts the member's name first, so a title must not start with it."""
    from hearth.seed import seed
    doc = seed()
    names = {m["id"]: m["firstName"] for m in doc["members"]}
    for section in ("events", "tasks"):
        for item in doc[section]:
            name = names.get(item.get("memberId"))
            assert not (name and item["title"].startswith(f"{name}:")), item["title"]


def test_hub_act_001_overview_shows_recent_holds_with_status(store):
    """T-804 step 9: the assistant can say a declined hold was not booked."""
    ops.load_demo(store, H, TODAY)
    assert ops.get_overview(store, H, TODAY)["recentHolds"] == []
    for n, (status, ref) in enumerate((("confirmed", "HFD-1"), ("declined", None))):
        hold = f"{n}" * 32
        store.add_watch({"holdId": hold, "householdId": H, "partner": "dental", "recordId": None, "turnId": "t",
                         "summary": f"Check-up {n}", "priceLabel": "£0.00",
                         "confirmUrl": f"http://127.0.0.1:8101/confirm?hold={hold}", "dateIso": None})
        store.update_watch(hold, status=status, **({"ref": ref} if ref else {}))
    holds = ops.get_overview(store, H, TODAY)["recentHolds"]
    assert {"partnerName": "Harrowmere Family Dental", "summary": "Check-up 0", "status": "confirmed",
            "ref": "HFD-1"} in holds
    assert {"partnerName": "Harrowmere Family Dental", "summary": "Check-up 1", "status": "declined"} in holds
    assert "/confirm?hold=" not in json.dumps(holds) and "0" * 32 not in json.dumps(holds)   # no links or ids
