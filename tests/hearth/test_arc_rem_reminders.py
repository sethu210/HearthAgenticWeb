"""ARC-REM-001, T-601..T-603: due items, the daily digest, the reminders network and its schedule.

Boundaries: the 7-day (pet treatment) and 30-day (renewal) windows, 29 February, and the
clock changes (today is London's date, whatever the UTC time).
"""

import json
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from pyhocon import ConfigFactory

from common.dates import today_london
from hearth import ops
from hearth.coded_tools.hearth_family_hub import hearth_tools
from hearth.coded_tools.hearth_reminders.reminder_tools import DueItems
from hearth.gateway import create_app
from hearth.logic.reminders import DIGEST_LINES, digest_lines, due_items
from hearth.store import Store
from scripts import build
from tests.hearth.conftest import TODAY, family

MOCK = {"MODEL": "mock", "OPENAI_API_KEY": "", "OPENAI_API_BASE": "", "FALLBACK_MODEL": ""}


def pet(last: str, weeks: int = 4) -> dict:
    return family(pets=[{"id": "p1", "name": "Biscuit", "species": "dog",
                         "treatments": [{"kind": "flea", "last": last, "intervalWeeks": weeks}]}])


def renewal(end: str) -> dict:
    return family(renewals=[{"id": "r1", "kind": "car_insurance", "provider": "Test", "endDate": end}])


def titles(state, today) -> list[str]:
    return [i["title"] for i in due_items(state, today)]


# --- windows (T-601) ----------------------------------------------------------------------

@pytest.mark.parametrize("last, expected", [
    ("2026-11-05", "soon"),           # due 3 Dec: today + 7
    ("2026-11-06", None),             # due 4 Dec: today + 8
    ("2026-10-29", "soon"),           # due today
    ("2026-10-28", "overdue"),        # due yesterday
])
def test_t601_pet_treatment_7_day_window(last, expected):
    items = due_items(pet(last), TODAY)
    assert [i["severity"] for i in items] == ([expected] if expected else [])


@pytest.mark.parametrize("end, shown", [("2026-12-26", True), ("2026-12-27", False), ("2026-11-26", True),
                                        ("2026-11-25", False)])
def test_t601_renewal_30_day_window(end, shown):
    assert bool(titles(renewal(end), TODAY)) is shown


def test_t601_29_february():
    assert titles(renewal("2028-02-29"), date(2028, 1, 30)) == ["Car insurance renews in 30 days"]
    assert titles(renewal("2028-02-29"), date(2028, 1, 29)) == []
    # A treatment last given on 22 Feb 2028 every week is due on the 29th.
    assert due_items(pet("2028-02-22", 1), date(2028, 2, 22))[0]["dueIso"] == "2028-02-29"
    # A yearly check-up last done on 29 Feb 2024 is due on 28 Feb 2025 (add_months clamps).
    state = family(checkups=[{"id": "c1", "memberId": "m1", "kind": "dental", "intervalMonths": 12,
                              "lastDone": "2024-02-29", "bookedFor": None}])
    assert titles(state, date(2025, 2, 28)) == []
    assert titles(state, date(2025, 3, 1)) == ["Maya's dental check-up is overdue"]


@pytest.mark.parametrize("utc, london", [
    (datetime(2027, 3, 27, 23, 30, tzinfo=timezone.utc), date(2027, 3, 27)),    # GMT, before the change
    (datetime(2027, 3, 28, 5, 30, tzinfo=timezone.utc), date(2027, 3, 28)),     # 06:30 BST, the run time
    (datetime(2026, 10, 24, 23, 30, tzinfo=timezone.utc), date(2026, 10, 25)),  # 00:30 BST on the change day
    (datetime(2026, 10, 25, 23, 30, tzinfo=timezone.utc), date(2026, 10, 25)),  # 23:30 GMT
])
def test_t601_dst_today_is_londons_date(utc, london):
    assert today_london(utc) == london


def test_t601_only_due_items_not_info():
    assert all(i["severity"] in ("overdue", "soon") for i in due_items(family(), TODAY))
    assert due_items(family(), TODAY) == []                  # sizes reminders are "info"


# --- the digest -----------------------------------------------------------------------------

def item(severity, title, due="2026-11-30", kind="task"):
    return {"severity": severity, "kind": kind, "title": title, "dueIso": due, "dueLabel": "x"}


def test_arc_rem_001_digest_at_most_6_lines():
    items = [item("soon", f"Task {n}") for n in range(9)]
    lines = digest_lines(items, TODAY)
    assert len(lines) == DIGEST_LINES == 6
    assert lines[:2] == ["Task 0 (Mon 30 Nov)", "Task 1 (Mon 30 Nov)"]
    assert lines[-1] == "And 4 more on the Today page."
    assert len(digest_lines(items[:6], TODAY)) == 6 and "more" not in digest_lines(items[:6], TODAY)[-1]


def test_arc_rem_001_digest_wording():
    lines = digest_lines([item("overdue", "Boiler service due"), item("overdue", "Maya's dental check-up is overdue"),
                          item("soon", "Pay trip", due=TODAY.isoformat()), item("soon", "INSET day Fri 4 Dec", due="2026-12-04"),
                          item("soon", "x" * 200)], TODAY)
    assert lines[:4] == ["Overdue: Boiler service due", "Maya's dental check-up is overdue", "Pay trip today",
                         "INSET day Fri 4 Dec"]
    assert len(lines[4]) == 120 and lines[4].endswith("…")
    assert digest_lines([], TODAY) == ["Nothing is overdue or due soon."]


# --- ops, the tool and the page (T-601, T-603) ----------------------------------------------

@pytest.fixture
def db(isolated_hearth_db):
    store = Store(isolated_hearth_db)
    ops.load_demo(store, "default", TODAY)
    return store


def test_t601_due_items_reads_unless_saving(db):
    before = db.load("default")
    result = ops.due_items(db, "default", {}, TODAY)
    assert result["ok"] and not result["saved"] and 1 <= len(result["lines"]) <= 6
    assert db.latest_digest("default") is None and db.load("default") == before
    saved = ops.due_items(db, "default", {"save": True}, TODAY)
    assert db.latest_digest("default")["text"] == "\n".join(saved["lines"])
    assert db.load("default") == before                                     # a digest is not a household change
    assert ops.due_items(db, "default", {"save": "yes"}, TODAY)["reason"] == "not_boolean"
    assert ops.due_items(db, "nobody", {}, TODAY)["reason"] == "no_household"


def test_arc_rem_001_keeps_the_last_30_digests(db):
    for n in range(35):
        db.add_digest("default", f"digest {n}")
    with db._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM digests").fetchone() == (30,)
    assert db.latest_digest("default")["text"] == "digest 34"


def test_t602_tool_uses_the_household_when_the_schedule_sends_no_sly_data(db):
    result = json.loads(__import__("asyncio").run(DueItems().async_invoke({"save": True}, {})))
    assert result["ok"] and result["saved"] and db.latest_digest("default")
    # Only this tool falls back; the chat tools still refuse without a household.
    assert hearth_tools.GetHouseholdOverview().invoke_sync({}, {}) == {"ok": False, "reason": "no_household"}


def test_t603_today_shows_the_latest_digest(db):
    client = TestClient(create_app(watch=False), base_url="http://127.0.0.1:8080")
    assert client.get("/api/today").json()["digest"] is None                 # hidden if none
    ops.due_items(db, "default", {"save": True})
    digest = client.get("/api/today").json()["digest"]
    assert digest["text"] and digest["at"]


# --- the network and the schedule (T-602) ---------------------------------------------------

@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    assert build.build(out, MOCK) == []
    return out / "servers" / "hearth"


def test_t602_manifest_runs_reminders_daily_at_0630(built):
    text = (built / "registries" / "manifest.hocon").read_text(encoding="utf-8")
    manifest = json.loads(text.split("\n", 1)[1])                              # after the header comment
    entry = manifest["hearth_reminders.hocon"]
    assert (entry["serve"], entry["periodic"]["cron_schedule"], entry["periodic"]["enable"]) == (True, "30 6 * * *", True)
    assert entry["periodic"]["sly_data"] == {"household_id": "default"}
    assert 'call due_items {"save": true}' in entry["periodic"]["text"]
    assert manifest["hearth_family_hub.hocon"] is True
    assert (built / "coded_tools" / "hearth_reminders" / "reminder_tools.py").exists()


def test_t602_network_is_event_invoked(built):
    network = ConfigFactory.parse_file(str(built / "registries" / "hearth_reminders.hocon"))
    tools = {t["name"]: t for t in network["tools"]}
    assert tools["hearth_reminder"]["function"]["invocation"] == "event"
    assert tools["hearth_reminder"]["tools"] == ["due_items"]
    assert tools["due_items"]["class"] == "reminder_tools.DueItems"


def test_t602_cron_override(tmp_path, monkeypatch):
    monkeypatch.setenv("REMINDERS_CRON", "*/5 * * * *")
    assert build.reminders_manifest()["periodic"]["cron_schedule"] == "*/5 * * * *"
