"""HUB-LOGIC-005..012: CSV, categories, recurring, weekly, renewals, ics, meters, chores."""

from datetime import date, datetime, timezone

import pytest

from hearth.logic import chores, ics, meters, money, renewals
from tests.hearth.conftest import TODAY, family

# Three common UK layouts (T-105). Fictional rows.
SIGNED_DMY = """Date,Description,Amount
20/11/2026,NETFLIX.COM,-12.99
21/11/2026,SALARY,"2,850.00"
"""
DEBIT_CREDIT_WITH_ACCOUNT = """Transaction Date,Transaction Type,Sort Code,Account Number,Transaction Description,Debit Amount,Credit Amount,Balance
2026-11-20,DEB,'11-22-33,12345678,TESCO STORES 2231,45.10,,1200.00
2026-11-21,FPI,'11-22-33,12345678,REFUND FROM SHOP,,10.00,1210.00
"""
PAID_IN_OUT_PREAMBLE = """"Account Name:","Joint account"
"Account Balance:","£1,234.00"

"Date","Transaction type","Description","Paid out","Paid in","Balance"
"20 Nov 2026","Direct debit","OCTOPUS ENERGY","£145.00","","£1,089.00"
"21 Nov 2026","Bank credit","PAYMENT FROM 40-11-22 87654321","","£20.00","£1,109.00"
"bad date","x","Broken row","£1.00","",""
"""


def test_hub_logic_005_signed_amount_dd_mm_yyyy():
    result = money.parse_csv(SIGNED_DMY)
    assert result == {"ok": True, "skipped": 0, "transactions": [
        {"date": "2026-11-20", "desc": "NETFLIX.COM", "amountP": -1299},
        {"date": "2026-11-21", "desc": "SALARY", "amountP": 285000}]}


def test_hub_logic_005_iso_and_debit_credit_columns_drop_account_details():
    result = money.parse_csv(DEBIT_CREDIT_WITH_ACCOUNT)
    assert result["transactions"] == [
        {"date": "2026-11-20", "desc": "TESCO STORES 2231", "amountP": -4510},
        {"date": "2026-11-21", "desc": "REFUND FROM SHOP", "amountP": 1000}]
    assert set(result["transactions"][0]) == {"date", "desc", "amountP"}      # HUB-DATA-002


def test_hub_logic_005_paid_in_out_with_preamble_masks_numbers():
    result = money.parse_csv(PAID_IN_OUT_PREAMBLE)
    assert result["ok"] and result["skipped"] == 1
    assert result["transactions"][0] == {"date": "2026-11-20", "desc": "OCTOPUS ENERGY", "amountP": -14500}
    assert "87654321" not in result["transactions"][1]["desc"]
    assert result["transactions"][1]["amountP"] == 2000


def test_hub_logic_005_refuses_undetectable_columns():
    assert money.parse_csv("Foo,Bar\n1,2\n")["reason"] == "columns_not_detected"
    assert money.parse_csv("")["reason"] == "empty_file"
    assert money.parse_csv("Date,Description,Amount\nnope,x,y\n")["reason"] == "no_rows"


def test_hub_logic_005_semicolon_and_amount_forms():
    result = money.parse_csv("Date;Details;Amount\n01/12/2026;CAFE;(3.50)\n02/12/26;REFUND;4.00 CR\n")
    assert [t["amountP"] for t in result["transactions"]] == [-350, 400]
    assert result["transactions"][1]["date"] == "2026-12-02"


@pytest.mark.parametrize("desc, category", [
    ("CARD PAYMENT TO TESCO STORES 2231", "groceries"),
    ("TESCO MOBILE", "mobile"),
    ("NETFLIX.COM", "subscriptions"),
    ("UBER EATS", "eating_out"),
    ("UBER TRIP", "transport"),
    ("OCTOPUS ENERGY DD", "energy"),
    ("BT GROUP PLC", "broadband"),
    ("LITTLE NEST NURSERY", "childcare"),
    ("ADMIRAL INSURANCE", "insurance"),
    ("COFFEE SHOP", "other"),
])
def test_hub_logic_006_rules(desc, category):
    assert money.categorise({"desc": desc}) == category


def test_hub_logic_006_override_per_description():
    overrides = {money.normalise_payee("COFFEE SHOP 123"): "eating_out"}
    assert money.categorise({"desc": "COFFEE SHOP 999"}, overrides) == "eating_out"


def monthly(desc, pence, dates):
    return [{"date": d, "desc": desc, "amountP": -p} for d, p in zip(dates, pence)]


def test_hub_logic_007_monthly_25_vs_36_days():
    ok = monthly("GYM ONE", [2000, 2000], ["2026-10-01", "2026-10-26"])       # 25 days
    too_long = monthly("GYM TWO", [2000, 2000], ["2026-10-01", "2026-11-06"])  # 36 days
    edge = monthly("GYM THREE", [2000, 2000], ["2026-10-01", "2026-11-05"])    # 35 days
    found = {r["payee"]: r["cadence"] for r in money.recurring(ok + too_long + edge)}
    assert found == {"GYM ONE": "monthly", "GYM THREE": "monthly"}


def test_hub_logic_007_yearly_price_rise_and_single_occurrence():
    txs = monthly("ADMIRAL INSURANCE", [54800, 61200], ["2025-12-20", "2026-12-21"])
    txs += monthly("ONE OFF SHOP", [999], ["2026-11-01"])
    txs.append({"date": "2026-11-02", "desc": "INCOME", "amountP": 5000})
    [found] = money.recurring(txs)
    assert (found["payee"], found["cadence"], found["priceRise"]) == ("ADMIRAL INSURANCE", "yearly", True)
    assert (found["lastP"], found["prevP"], found["lastLabel"]) == (61200, 54800, "£612.00")


def test_hub_logic_007_duplicates_in_same_group():
    txs = (monthly("NETFLIX.COM", [1099, 1099], ["2026-10-01", "2026-11-01"])
           + monthly("DISNEY PLUS", [799, 799], ["2026-10-05", "2026-11-05"])
           + monthly("SPOTIFY", [1199, 1199], ["2026-10-07", "2026-11-07"]))
    found = {r["payee"]: r["duplicates"] for r in money.recurring(txs)}
    assert found == {"NETFLIX": ["DISNEY PLUS"], "DISNEY PLUS": ["NETFLIX"], "SPOTIFY": []}


def test_hub_logic_008_weekly_vs_budget_mon_to_sun():
    txs = [{"date": "2026-11-22", "desc": "TESCO", "amountP": -1000},     # Sun before: excluded
           {"date": "2026-11-23", "desc": "TESCO", "amountP": -6000},     # Mon
           {"date": "2026-11-29", "desc": "ALDI", "amountP": -3500},      # Sun
           {"date": "2026-11-30", "desc": "TESCO", "amountP": -9999},     # next Mon: excluded
           {"date": "2026-11-25", "desc": "GREGGS", "amountP": -500},
           {"date": "2026-11-25", "desc": "SALARY", "amountP": 100000}]
    result = money.weekly(txs, {"weeklySpendP": 10000, "weeklyGroceriesP": 9000}, "2026-11-26")
    assert result["weekStartIso"] == "2026-11-23" and result["weekEndIso"] == "2026-11-29"
    assert result["totalP"] == 10000 and result["over"] is False
    groceries = next(c for c in result["categories"] if c["category"] == "groceries")
    assert (groceries["spentP"], groceries["over"], groceries["spentLabel"]) == (9500, True, "£95.00")


def test_hub_logic_009_radar_45_vs_46_days():
    state = family(renewals=[
        {"id": "r1", "kind": "car_insurance", "endDate": "2027-01-10", "annualP": 61200, "lastYearP": 54800},
        {"id": "r2", "kind": "home_insurance", "endDate": "2027-01-11"},
        {"id": "r3", "kind": "breakdown", "endDate": "2026-11-25"}])
    [item] = renewals.radar(state, TODAY)
    assert (item["id"], item["daysLeft"], item["changeP"], item["changePct"]) == ("r1", 45, 6400, 11.7)
    assert item["checklist"] == ["Get 2 quotes", "Check whether it auto-renews", "Ask for a loyalty price"]


def unfold(text: str) -> str:
    return text.replace("\r\n ", "")


def test_hub_logic_010_ics_structure():
    now = datetime(2026, 11, 26, 9, 0, tzinfo=timezone.utc)
    text = ics.build([{"id": "e1", "title": "Dentist; Maya, check-up", "date": "2026-12-10",
                       "start": "16:15", "end": "16:45"},
                      {"id": "r1-end", "title": "Car insurance renewal", "date": "2026-12-21"}], now=now)
    assert text.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    body = unfold(text)
    assert "BEGIN:VTIMEZONE\r\nTZID:Europe/London" in body
    assert "UID:e1@hearth" in body and "UID:r1-end@hearth" in body
    assert "DTSTART;TZID=Europe/London:20261210T161500" in body
    assert "DTEND;TZID=Europe/London:20261210T164500" in body
    assert "DTSTART;VALUE=DATE:20261221" in body and "DTEND;VALUE=DATE:20261222" in body
    assert "SUMMARY:Dentist\\; Maya\\, check-up" in body
    assert body.count("BEGIN:VALARM") == 4 and "TRIGGER:-P7D" in body and "TRIGGER:-P1D" in body
    assert "DTSTAMP:20261126T090000Z" in body
    assert ics.build([{"id": "e1", "title": "x", "date": "2026-12-10"}], now=now) == \
        ics.build([{"id": "e1", "title": "x", "date": "2026-12-10"}], now=now)      # stable


def test_hub_logic_010_folding_keeps_utf8_characters():
    line = "SUMMARY:" + "£" * 60
    folded = ics.fold(line)
    assert all(len(part.encode()) <= 75 for part in folded.split("\r\n"))
    assert folded.replace("\r\n ", "") == line


def test_hub_logic_011_meter_rise_25_vs_26_percent():
    readings = [{"kind": "gas", "date": "2026-09-01", "reading": 1000},
                {"kind": "gas", "date": "2026-09-11", "reading": 1100},     # 10/day
                {"kind": "gas", "date": "2026-09-21", "reading": 1225},     # 12.5/day: +25%
                {"kind": "gas", "date": "2026-10-01", "reading": 1383}]     # 15.8/day: +26.4%
    periods = meters.trend(readings)["gas"]
    assert [p["flag"] for p in periods] == [False, False, True]
    assert periods[1]["risePct"] == 25.0


def test_hub_logic_011_lower_reading_resets():
    readings = [{"kind": "electricity", "date": "2026-09-01", "reading": 5000},
                {"kind": "electricity", "date": "2026-10-01", "reading": 100},
                {"kind": "electricity", "date": "2026-10-11", "reading": 200}]
    assert [p["usage"] for p in meters.trend(readings)["electricity"]] == [100]


def test_hub_logic_012_chores_tally_week():
    state = family(chores=[
        {"id": "ch1", "memberId": "m1", "title": "Feed dog", "valueP": 50,
         "doneDates": ["2026-11-22", "2026-11-23", "2026-11-29", "2026-11-30"]},
        {"id": "ch2", "memberId": "m3", "title": "Adult chore", "valueP": 100, "doneDates": ["2026-11-24"]}])
    result = chores.tally(state, "2026-11-26")
    maya = next(r for r in result if r["memberId"] == "m1")
    assert (maya["totalP"], maya["totalLabel"], maya["items"][0]["done"]) == (100, "£1.00", 2)
    assert {r["memberId"] for r in result} == {"m1", "m2"}          # children only
