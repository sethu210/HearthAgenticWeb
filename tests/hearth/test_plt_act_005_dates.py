"""PLT-ACT-005 / T-103: dates (Europe/London, labels) and money (pence)."""

from datetime import date, datetime, timezone

import pytest

from hearth.logic import dates


def test_plt_act_005_label_and_iso():
    assert dates.label(date(2026, 12, 4)) == "Fri 4 Dec 2026"
    assert dates.dated("2026-12-04") == {"iso": "2026-12-04", "label": "Fri 4 Dec 2026"}


def test_plt_act_005_money_label():
    assert dates.money_label(1250) == "£12.50"
    assert dates.money_label(5) == "£0.05"
    assert dates.money_label(-1299) == "-£12.99"
    assert dates.money_label(123456) == "£1,234.56"


@pytest.mark.parametrize("utc, london_day", [
    (datetime(2026, 6, 30, 22, 59, tzinfo=timezone.utc), date(2026, 6, 30)),   # 23:59 BST
    (datetime(2026, 6, 30, 23, 0, tzinfo=timezone.utc), date(2026, 7, 1)),     # 00:00 BST
    (datetime(2026, 12, 31, 23, 59, tzinfo=timezone.utc), date(2026, 12, 31)),  # GMT
])
def test_plt_act_005_today_is_london(utc, london_day):
    assert dates.today_london(utc) == london_day


def test_plt_act_005_dst_boundaries():
    # Clocks go forward 01:00 UTC on Sun 29 Mar 2026, back 01:00 UTC on Sun 25 Oct 2026.
    before = dates.to_london(datetime(2026, 3, 29, 0, 59, tzinfo=timezone.utc))
    after = dates.to_london(datetime(2026, 3, 29, 1, 0, tzinfo=timezone.utc))
    assert (before.hour, before.minute, before.tzname()) == (0, 59, "GMT")
    assert (after.hour, after.tzname()) == (2, "BST")
    autumn = dates.to_london(datetime(2026, 10, 25, 1, 0, tzinfo=timezone.utc))
    assert (autumn.hour, autumn.tzname()) == (1, "GMT")
    assert dates.london_datetime(date(2026, 7, 1), "15:30").utcoffset().total_seconds() == 3600
    assert dates.london_datetime(date(2026, 12, 1), "15:30").utcoffset().total_seconds() == 0
    # Day arithmetic across the change is whole days.
    assert dates.days_between(date(2026, 3, 28), date(2026, 3, 30)) == 2


def test_plt_act_005_add_months_clamps():
    assert dates.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert dates.add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert dates.add_months(date(2028, 2, 29), 12) == date(2029, 2, 28)
    assert dates.add_months(date(2026, 3, 10), -7) == date(2025, 8, 10)


def test_plt_act_005_formats_checked():
    assert dates.is_iso_date("2026-02-28") and not dates.is_iso_date("2026-02-30")
    assert not dates.is_iso_date("04/12/2026")
    assert dates.is_time("09:05") and not dates.is_time("9:05") and not dates.is_time("24:00")
    assert dates.is_month("2027-06") and not dates.is_month("2027-13")
    assert dates.month_end("2028-02") == date(2028, 2, 29)
    with pytest.raises(ValueError):
        dates.parse_date("2026-13-01")


def test_plt_act_005_week_start_and_age():
    assert dates.week_start(date(2026, 11, 29)) == date(2026, 11, 23)   # Sun -> Mon
    assert dates.week_start(date(2026, 11, 23)) == date(2026, 11, 23)
    assert dates.age_on(2019, date(2026, 11, 28)) == 7
    assert dates.age_on(2019, date(2027, 3, 1)) == 7
