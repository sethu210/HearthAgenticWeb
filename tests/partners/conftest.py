"""Booking template test data (BKG-TEST-001).

REAL_SITES: every booking partner with a site.json (tests run against each one's data).
Synthetic session and stay sites cover the slot kinds no real MVP site uses yet.
NOW is fixed: Mon 30 Nov 2026 08:00 in London (GMT, so also 08:00 UTC).
"""

import copy
from datetime import datetime, timezone

import pytest

from common.config import load_config
from partners.booking.site import SITES_DIR, load_site, validate_site, with_registry
from partners.booking.store import BookingStore

NOW = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)
CONFIG = load_config()
REAL_SITES = sorted(s["id"] for s in CONFIG["sites"]
                    if s["kind"] == "booking" and (SITES_DIR / s["id"] / "site.json").exists())

BASE = {
    "tagline": "Test site", "address": "Fictional address, Hullbridge", "phone": "01632 960199",
    "email": "hello@test.example", "resources": [],
    "policies": [{"title": "Test", "text": "Test policy."}],
    "rules": {"bookAheadDays": 28, "minNoticeHours": 2, "maxPerBooking": 1},
    "cannotDo": ["anything else"], "sampleQueries": ["a?", "b?", "c?", "d?"], "seedBusyRate": 0,
    "closedDates": [],
}

SESSION_SITE = {
    **BASE, "id": "sessiontest", "name": "Session Test", "businessKind": "leisure centre", "slotKind": "session",
    "hours": [{"weekday": d, "open": "08:00", "close": "20:00"} for d in ("Mon", "Wed", "Sat")],
    "closedDates": ["2026-12-12"],
    "categories": [{"id": "child", "label": "Child"}, {"id": "family", "label": "Family"}],
    "services": [
        {"id": "swim", "name": "Swimming stage 1", "pricesP": {"child": 6500}, "categories": ["child"],
         "session": {"capacity": 2, "sessions": [{"weekday": "Sat", "start": "09:00", "end": "09:45"}],
                     "courseWeeks": 3, "ageMin": 4, "ageMax": 11}},
        {"id": "football", "name": "Junior football", "pricesP": {"child": 500, "family": 900},
         "categories": ["child", "family"],
         "session": {"capacity": 1, "sessions": [{"weekday": "Wed", "start": "17:00", "end": "18:00"}]}},
    ],
}

STAY_SITE = {
    **BASE, "id": "staytest", "name": "Stay Test", "businessKind": "holiday cottages", "slotKind": "stay",
    "hours": [{"weekday": "Mon", "open": "09:00", "close": "17:00"}],
    "categories": [{"id": "family", "label": "Family"}],
    "services": [{"id": "cottage", "name": "Cottage stay", "pricesP": {"family": 9000}, "categories": ["family"],
                  "stay": {"units": [{"id": "sea", "name": "Seaview", "sleeps": 4},
                                     {"id": "mill", "name": "Old Mill", "sleeps": 6}],
                           "minNights": 2, "maxNights": 7, "changeoverDays": ["Mon", "Fri"]}}],
}


def registered(data: dict) -> dict:
    assert validate_site(data) == [], validate_site(data)
    return with_registry(copy.deepcopy(data), "TST", "http://127.0.0.1:8199", front_agent="test_assistant")


@pytest.fixture
def store(tmp_path):
    return BookingStore(tmp_path / "test.db")


@pytest.fixture
def dental():
    """Dental's real data with no seeded busy slots, so edges are exact."""
    site = load_site("dental")
    site["seedBusyRate"] = 0
    return site


@pytest.fixture
def session_site():
    return registered(SESSION_SITE)


@pytest.fixture
def stay_site():
    return registered(STAY_SITE)
