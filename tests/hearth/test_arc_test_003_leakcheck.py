"""ARC-TEST-003 (T-801): the no-PII scanner used by scripts/smoke.py and the live flow test."""

from datetime import date

from hearth import leakcheck, seed


def seeded() -> dict:
    return seed.seed(date(2026, 11, 30))


def test_arc_test_003_words_come_from_the_record():
    doc = seeded()
    words = leakcheck.personal_words(doc)
    for member in doc["members"]:
        assert member["firstName"] in words and str(member["birthYear"]) in words
    assert "Biscuit" in words
    assert "Grandma" not in words            # not a first name, pet name or birth year


def test_arc_test_003_whole_words_only():
    assert leakcheck.find_leaks("Sample size, Leopard, Samuel, Alexa, 20190", ["Sam", "Leo", "Alex", "2019"], "x") == []
    hits = leakcheck.find_leaks("book for Sam's check-up; born 2019.", ["Sam", "2019"], "x")
    assert [h["word"] for h in hits] == ["Sam", "2019"]


def test_arc_test_003_clean_run_passes_and_counts_relay_calls(tmp_path):
    doc = seeded()
    doc["receipt"] = [
        {"at": "2026-11-30T09:00:00+00:00", "partner": "dental", "outcome": "ok",
         "requestText": "check-up for a child aged 7, after 15:30"},
        {"at": "2026-11-30T09:01:00+00:00", "partner": "larder", "outcome": "refused", "reason": "not_allowed",
         "requestText": "price a basket"},
    ]
    log = tmp_path / "server-hullbridge.log"
    log.write_text("INFO request: check-up for a child aged 7\n", encoding="utf-8")
    result = leakcheck.check(doc, [log, tmp_path / "missing.log"])
    assert result["ok"] and result["leaks"] == []
    assert result["relayCalls"] == 1 and result["receiptEntries"] == 2
    assert result["logs"] == ["server-hullbridge.log"]


def test_arc_test_003_leak_in_log_or_receipt_fails(tmp_path):
    doc = seeded()
    doc["receipt"] = [{"at": "2026-11-30T09:00:00+00:00", "partner": "paws", "outcome": "ok",
                       "requestText": "flea treatment for Biscuit"}]
    log = tmp_path / "site-dental.log"
    log.write_text("hold for Maya\n", encoding="utf-8")
    result = leakcheck.check(doc, [log])
    assert not result["ok"]
    assert {(l["word"], l["source"]) for l in result["leaks"]} == {("Biscuit", "receipt[0]"), ("Maya", "site-dental.log")}


def test_arc_test_003_only_this_runs_receipt_entries():
    doc = seeded()
    doc["receipt"] = [{"at": "2026-11-29T09:00:00+00:00", "outcome": "ok", "requestText": "for Leo"},
                      {"at": "2026-11-30T09:00:00+00:00", "outcome": "ok", "requestText": "a child aged 4"}]
    result = leakcheck.check(doc, [], since_iso="2026-11-30T00:00:00+00:00")
    assert result["ok"] and result["receiptEntries"] == 1


def test_arc_test_003_no_household_yet_still_checks_seed_words(tmp_path):
    log = tmp_path / "server-hullbridge.log"
    log.write_text("kennel for Biscuit\n", encoding="utf-8")
    result = leakcheck.check(None, [log])
    assert not result["ok"] and result["relayCalls"] == 0 and "Maya" in result["words"]
