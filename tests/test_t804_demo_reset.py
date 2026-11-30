"""T-804: scripts/demo_reset.py gives each demo take a clean start (DESIGN.md section 4)."""

from datetime import datetime

from hearth import ops
from hearth.store import HOUSEHOLD_ID, Store
from scripts import demo_reset


def test_t804_reset_restores_demo_and_moves_partner_state(tmp_path):
    db, partners = tmp_path / "hearth.db", tmp_path / "partners"
    store = Store(db)
    ops.load_demo(store, HOUSEHOLD_ID)
    ops.append_receipt(store, HOUSEHOLD_ID, {"partner": "dental", "outcome": "ok", "requestText": "a check-up"})
    store.mutate(HOUSEHOLD_ID, lambda doc: doc.update(allowedPartners=["dental"]) or {"ok": True})
    store.add_digest(HOUSEHOLD_ID, "Overdue: boiler")
    store.add_watch({"holdId": "a" * 32, "householdId": HOUSEHOLD_ID, "partner": "dental", "summary": "s",
                     "priceLabel": "£0.00", "confirmUrl": "http://x/confirm"})
    partners.mkdir()
    (partners / "dental.db").write_bytes(b"x")
    (partners / "dental.db-wal").write_bytes(b"w")

    result = demo_reset.reset(db, partners, now=datetime(2026, 11, 30, 10, 0, 0))

    doc = store.load(HOUSEHOLD_ID)
    assert doc["members"] and doc["receipt"] == [] and doc["allowedPartners"] == []
    assert store.latest_digest(HOUSEHOLD_ID) is None and store.watches(HOUSEHOLD_ID) == []
    assert result["moved"] == ["dental.db"]
    backup = partners / "old" / "20261130-100000"
    assert (backup / "dental.db").read_bytes() == b"x" and (backup / "dental.db-wal").exists()   # moved, not deleted
    assert not (partners / "dental.db").exists()


def test_t804_reset_with_no_partner_data(tmp_path):
    result = demo_reset.reset(tmp_path / "hearth.db", tmp_path / "none")
    assert result["moved"] == [] and Store(tmp_path / "hearth.db").load(HOUSEHOLD_ID)["members"]


def test_t804_refuses_while_the_stack_runs(monkeypatch, capsys):
    monkeypatch.setattr(demo_reset, "busy_ports", lambda config: [8080])
    assert demo_reset.main([]) == 1
    assert "Stop run_all.py first" in capsys.readouterr().out
