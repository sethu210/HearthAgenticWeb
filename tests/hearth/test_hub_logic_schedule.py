"""HUB-LOGIC-001..004: briefing, kit, clashes, free slots (boundary tests)."""

from datetime import date, timedelta

import pytest

from hearth.logic.briefing import briefing
from hearth.logic.clashes import clashes
from hearth.logic.free_slots import UnknownMember, free_slots
from hearth.logic.kit import kit_for_day
from hearth.schema import validate_doc
from tests.hearth.conftest import TODAY, family

T = TODAY                                   # Thu 26 Nov 2026


def iso(days: int) -> str:
    return (T + timedelta(days=days)).isoformat()


def kinds(items, kind):
    return [i for i in items if i["kind"] == kind]


# ------------------------------------------------------------------ HUB-LOGIC-001

def test_hub_logic_001_checkup_overdue_boundary():
    state = family(checkups=[
        {"id": "c1", "memberId": "m1", "kind": "dental", "intervalMonths": 6, "lastDone": "2026-05-26"},
        {"id": "c2", "memberId": "m2", "kind": "dental", "intervalMonths": 6, "lastDone": "2026-05-25"},
        {"id": "c3", "memberId": "m1", "kind": "eye", "intervalMonths": 6, "lastDone": "2026-05-01",
         "bookedFor": iso(5)},
    ])
    validate_doc(state)
    found = kinds(briefing(state, T), "checkup")
    assert [i["id"] for i in found] == ["c2"]            # due today is not overdue; booked skipped
    assert found[0]["severity"] == "overdue" and found[0]["title"] == "Leo's dental check-up is overdue"
    assert found[0]["action"]["label"] == "Ask assistant to book"


def test_hub_logic_001_renewal_30_vs_31_days():
    state = family(renewals=[{"id": "r1", "kind": "car_insurance", "endDate": iso(30)},
                             {"id": "r2", "kind": "home_insurance", "endDate": iso(31)}])
    assert [i["id"] for i in kinds(briefing(state, T), "renewal")] == ["r1"]


def test_hub_logic_001_vehicle_and_vaccine_30_days_pet_treatment_7_days():
    state = family(
        vehicles=[{"id": "v1", "label": "Car", "motDue": iso(30), "serviceDue": iso(31), "taxDue": iso(-1)}],
        pets=[{"id": "p1", "name": "Biscuit",
               "treatments": [{"kind": "flea", "intervalWeeks": 4, "last": (T - timedelta(days=21)).isoformat()},
                              {"kind": "worming", "intervalWeeks": 4, "last": (T - timedelta(days=20)).isoformat()}],
               "vaccines": [{"name": "booster", "due": iso(30)}, {"name": "kennel cough", "due": iso(31)}]}])
    items = briefing(state, T)
    vehicle = {i["title"].split(": ")[1].split(" ")[0]: i["severity"] for i in kinds(items, "vehicle")}
    assert vehicle == {"MOT": "soon", "car": "overdue"}
    pet_titles = [i["title"] for i in kinds(items, "pet")]
    assert pet_titles == ["Biscuit: flea treatment due", "Biscuit: booster vaccine due"]


def test_hub_logic_001_documents_6_months_and_schemes_14_days():
    state = family(documents=[{"id": "d1", "memberId": "m3", "kind": "passport", "expires": "2027-04"},
                              {"id": "d2", "memberId": "m3", "kind": "railcard", "expires": "2027-05"}],
                   schemes=[{"id": "s1", "name": "Childcare reconfirmation", "next": iso(14)},
                            {"id": "s2", "name": "Other scheme", "next": iso(15)}])
    items = briefing(state, T)
    assert [i["id"] for i in kinds(items, "document")] == ["d1"]   # 30 Apr <= 26 May 2027 < 31 May
    assert [i["id"] for i in kinds(items, "scheme")] == ["s1"]


def test_hub_logic_001_sizes_180_days():
    state = family()
    state["members"][0]["sizes"] = {"checked": (T - timedelta(days=180)).isoformat()}
    state["members"][1]["sizes"] = {"checked": (T - timedelta(days=181)).isoformat()}
    assert [i["memberId"] for i in kinds(briefing(state, T), "sizes")] == ["m2"]


def test_hub_logic_001_events_tasks_bins_occasions():
    state = family(
        events=[{"id": "e1", "date": iso(0), "title": "Today thing"},
                {"id": "e2", "date": iso(1), "title": "Tomorrow thing", "start": "09:00"},
                {"id": "e3", "date": iso(2), "title": "Later thing"}],
        tasks=[{"id": "t1", "title": "Old", "due": iso(-1), "status": "open"},
               {"id": "t2", "title": "Done", "due": iso(0), "status": "done"},
               {"id": "t3", "title": "Soon", "due": iso(2), "status": "open"}],
        bins=[{"kind": "recycling", "weekday": "Fri", "everyWeeks": 2, "anchor": iso(1)},
              {"kind": "garden", "weekday": "Fri", "everyWeeks": 2, "anchor": iso(-6)}],
        occasions=[{"id": "o1", "kind": "birthday", "who": "Grandma", "date": iso(21), "status": "idea"},
                   {"id": "o2", "kind": "birthday", "who": "Ann", "date": iso(22), "status": "idea"},
                   {"id": "o3", "kind": "birthday", "who": "Bob", "date": iso(3), "status": "given"}])
    items = briefing(state, T)
    assert [i["title"] for i in kinds(items, "event")] == ["Today: Today thing", "Tomorrow 09:00: Tomorrow thing"]
    tasks = kinds(items, "task")
    assert [(i["id"], i["severity"]) for i in tasks] == [("t1", "overdue")]
    assert [i["title"] for i in kinds(items, "bins")] == ["Recycling bin out tonight"]
    assert [i["id"] for i in kinds(items, "occasion")] == ["o1"]


def test_hub_logic_001_holiday_gap_needs_childcare():
    state = family(schoolTerms=[{"kind": "inset", "date": iso(1)},           # Fri
                                {"kind": "inset", "date": iso(20)}],         # outside 14 days
                   events=[])
    gaps = kinds(briefing(state, T), "holiday_gap")
    assert len(gaps) == 1 and gaps[0]["dueIso"] == iso(1)
    state["events"] = [{"id": "e1", "date": iso(1), "title": "Holiday club", "kind": "childcare"}]
    assert kinds(briefing(state, T), "holiday_gap") == []


def test_hub_logic_001_half_term_grouped_and_sorted():
    state = family(schoolTerms=[{"kind": "half_term", "from": iso(4), "to": iso(8)}])  # Mon–Fri
    gaps = kinds(briefing(state, T), "holiday_gap")
    assert len(gaps) == 1 and gaps[0]["title"].startswith("No childcare booked for 5 days of half term")
    items = briefing(family(tasks=[{"id": "t1", "title": "A", "due": iso(-2), "status": "open"}],
                            renewals=[{"id": "r1", "kind": "x", "endDate": iso(3)}]), T)
    assert [i["severity"] for i in items if i["kind"] != "sizes"] == ["overdue", "soon"]


def test_hub_logic_001_subscription_findings():
    txs = [{"date": "2026-08-01", "desc": "NETFLIX.COM", "amountP": -1099},
           {"date": "2026-09-01", "desc": "NETFLIX.COM", "amountP": -1299},
           {"date": "2026-08-03", "desc": "DISNEY PLUS", "amountP": -799},
           {"date": "2026-09-03", "desc": "DISNEY PLUS", "amountP": -799}]
    state = family()
    state["money"]["transactions"] = txs
    titles = [i["title"] for i in kinds(briefing(state, T), "subscription")]
    assert "Netflix went up from £10.99 to £12.99" in titles
    assert "2 video streaming subscriptions: Disney Plus, Netflix" in titles


# ------------------------------------------------------------------ HUB-LOGIC-002

def test_hub_logic_002_kit_for_day():
    state = family(
        events=[{"id": "e1", "date": "2026-11-26", "title": "PE kit", "memberId": "m1", "kind": "kit",
                 "recurring": "weekly"},
                {"id": "e2", "date": "2026-11-26", "title": "Trip", "memberId": "m1", "kind": "school"}],
        clubs=[{"id": "k1", "memberId": "m1", "title": "Swimming", "weekday": "Thu", "start": "17:00",
                "end": "17:45", "kit": "Swimming bag"},
               {"id": "k2", "memberId": "m2", "title": "Football", "weekday": "Thu", "start": "16:00",
                "end": "16:45"}])
    assert kit_for_day(state, "2026-12-03") == [   # a week later: weekly PE kit repeats
        {"memberId": "m1", "firstName": "Maya", "items": ["PE kit", "Swimming bag"]},
        {"memberId": "m2", "firstName": "Leo", "items": ["Football kit"]}]
    assert kit_for_day(state, "2026-12-02") == []
    state["schoolTerms"] = [{"kind": "inset", "date": "2026-12-03"}]
    assert kit_for_day(state, "2026-12-03") == [
        {"memberId": "m1", "firstName": "Maya", "items": ["PE kit"]}]      # clubs off on closures


# ------------------------------------------------------------------ HUB-LOGIC-003

def test_hub_logic_003_overlap_and_touching():
    state = family(events=[
        {"id": "e1", "date": iso(0), "title": "Dentist", "start": "16:00", "end": "16:30", "memberId": "m1"},
        {"id": "e2", "date": iso(0), "title": "Party", "start": "16:15", "end": "18:00", "memberId": "m1"},
        {"id": "e3", "date": iso(0), "title": "Piano", "start": "18:00", "end": "18:30", "memberId": "m1"}])
    found = [c for c in clashes(state, iso(0), iso(0)) if c["kind"] == "overlap"]
    assert len(found) == 1 and found[0]["items"] == ["Dentist", "Party"]
    assert (found[0]["start"], found[0]["end"]) == ("16:15", "16:30")


def test_hub_logic_003_pickup_when_every_adult_busy():
    busy = [{"id": "e1", "date": iso(0), "title": "Work", "start": "14:00", "end": "16:00", "memberId": "m3"},
            {"id": "e2", "date": iso(0), "title": "Shift", "start": "15:00", "end": "15:05", "memberId": "m4"}]
    state = family(events=busy)
    pickups = [c for c in clashes(state, iso(0), iso(0)) if c["kind"] == "pickup"]
    assert {c["memberId"] for c in pickups} == {"m1", "m2"}
    state["events"] = busy[:1]                          # one adult free -> no clash
    assert [c for c in clashes(state, iso(0), iso(0)) if c["kind"] == "pickup"] == []
    state["events"] = busy
    state["schoolTerms"] = [{"kind": "inset", "date": iso(0)}]
    assert [c for c in clashes(state, iso(0), iso(0)) if c["kind"] == "pickup"] == []


# ------------------------------------------------------------------ HUB-LOGIC-004

def slot(day: int, start: str, end: str) -> dict:
    return {"date": iso(day), "start": start, "end": end}


AVAILABILITY = [{"weekday": "Thu", "from": "15:30", "to": "18:00"},
                {"weekday": "Fri", "from": "15:30", "to": "18:00"},
                {"weekday": "Sat", "from": "09:00", "to": "12:00"}]


def test_hub_logic_004_slot_on_availability_edge():
    state = family(availability=AVAILABILITY)
    result = free_slots(state, [slot(0, "15:30", "15:45"), slot(0, "17:45", "18:00"),
                                slot(0, "15:00", "15:45"), slot(0, "17:50", "18:05")], "m1", T)
    assert [(s["start"], s["end"]) for s in result["fits"]] == [("15:30", "15:45"), ("17:45", "18:00")]
    assert result["fits"][0]["dateLabel"] == "Thu 26 Nov 2026"
    assert [r["reasons"] for r in result["removed"]] == [["outside_availability", "school_hours"],
                                                         ["outside_availability"]]


def test_hub_logic_004_school_hours_and_closures():
    state = family(availability=[{"weekday": "Fri", "from": "08:00", "to": "18:00"}])
    assert free_slots(state, [slot(1, "15:00", "15:15")], "m1", T)["removed"][0]["reasons"] == ["school_hours"]
    assert free_slots(state, [slot(1, "15:15", "15:30")], "m1", T)["fits"]   # touches school end
    assert free_slots(state, [slot(1, "10:00", "10:15")], "m3", T)["fits"]   # adults have no school
    state["schoolTerms"] = [{"kind": "inset", "date": iso(1)}]
    assert free_slots(state, [slot(1, "10:00", "10:15")], "m1", T)["fits"]   # INSET: no school
    state["schoolTerms"] = [{"kind": "half_term", "from": iso(-1), "to": iso(3)}]
    assert free_slots(state, [slot(1, "10:00", "10:15")], "m1", T)["fits"]


def test_hub_logic_004_events_clubs_past_and_format():
    state = family(availability=AVAILABILITY,
                   events=[{"id": "e1", "date": iso(1), "title": "Party", "start": "16:00", "end": "17:00",
                            "memberId": "m1"},
                           {"id": "e2", "date": iso(1), "title": "All day trip", "memberId": "m1"}],
                   clubs=[{"id": "k1", "memberId": "m1", "title": "Swimming", "weekday": "Sat",
                           "start": "09:00", "end": "09:45"}])
    result = free_slots(state, [slot(1, "16:30", "16:45"), slot(1, "17:00", "17:15"),
                                slot(2, "09:30", "09:45"), slot(2, "09:45", "10:00"),
                                slot(-7, "15:30", "15:45"), {"date": "26/11/2026", "start": "x"}], "m1", T)
    assert [(s["date"], s["start"]) for s in result["fits"]] == [(iso(1), "17:00"), (iso(2), "09:45")]
    assert [r["reasons"] for r in result["removed"]] == [
        ["event:Party"], ["club:Swimming"], ["in_past"], ["bad_format"]]


def test_hub_logic_004_unknown_member():
    with pytest.raises(UnknownMember):
        free_slots(family(), [slot(0, "15:30", "15:45")], "m9", T)


def test_hub_logic_004_child_slot_needs_an_adult_free():
    """T-809: a child's slot is removed when every adult has an event or club then."""
    busy = lambda mid, title: {"id": title, "date": iso(1), "title": title, "start": "15:00", "end": "17:00",
                               "memberId": mid}
    adults = [m["id"] for m in family()["members"] if m["role"] == "adult"]
    state = family(availability=AVAILABILITY, events=[busy(a, f"Out {a}") for a in adults])
    result = free_slots(state, [slot(1, "16:00", "16:20"), slot(1, "17:00", "17:20")], "m1", T)
    assert [s["start"] for s in result["fits"]] == ["17:00"]                   # touching the end is fine
    assert result["removed"][0]["reasons"] == ["no_adult_free"]
    state = family(availability=AVAILABILITY, events=[busy(adults[0], "Out")])  # one adult still free
    assert free_slots(state, [slot(1, "16:00", "16:20")], "m1", T)["fits"]
    assert free_slots(state, [slot(1, "16:00", "16:20")], adults[1], T)["fits"]   # an adult's own slot
