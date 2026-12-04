"""Demo family (HUB-DATA-004): fictional, with every date relative to today.

Sam and Alex (adults), Maya (7) and Leo (4), and Biscuit the dog. The seed always
yields overdue items (Maya's dental check-up, the boiler service, a consent slip) and
upcoming ones (car insurance, MOT, an INSET day with no childcare, Grandma's birthday).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from common.demo_calendar import half_term as demo_half_term
from common.demo_calendar import inset_day, next_school_day
from hearth.logic.dates import add_months, today_london, week_start, weekday
from hearth.schema import SCHEMA_VERSION, empty_doc, validate_doc


def birth_year_for_age(age: int, today: date) -> int:
    """Inverse of dates.age_on, so the seeded ages hold on any date."""
    return today.year - age - (1 if today.month < 7 else 0)


def iso(day: date) -> str:
    return day.isoformat()


def _open_day(t: date, at_least: int, taken: set[date]) -> date:
    """The first school day at least `at_least` days after t that isn't in `taken`."""
    day = next_school_day(t, at_least)
    while day in taken:
        day = next_school_day(day, 1)
    return day


def demo_letter(today: date | None = None) -> str:
    """HUB-DATA-004: the school letter for demo step 3, dated from today. Its three items are
    not in the seed and fall on school days with no seeded event and no INSET day."""
    t = today or today_london()
    doc = seed(t)
    taken = {inset_day(t)} | {date.fromisoformat(e["date"]) for e in doc["events"]}
    days = []
    for at_least in (3, 5, 8):
        day = _open_day(t, at_least, taken | set(days))
        days.append(day)
    assembly, books, bake_sale = (f"{day.strftime('%A')} {day.day} {day.strftime('%B')}" for day in days)
    return (f"Here's a letter from school: Year 2's class assembly is on {assembly} at 9:00, and parents "
            f"are welcome. Please return library books by {books}. Our bake sale is on {bake_sale}: "
            f"please send in a cake, and remember the school is nut-free. Add what matters to the calendar.")


def seed(today: date | None = None) -> dict[str, Any]:
    t = today or today_london()
    d = lambda days: t + timedelta(days=days)          # noqa: E731
    months = lambda n: add_months(t, n)                 # noqa: E731

    pe_day = next_school_day(t)                         # PE kit today (or the next school day)
    inset = inset_day(t)                                # shared with Leisure's holiday club (PTN-3)
    def open_day(at_least: int) -> date:                # a school day that isn't the INSET day
        return _open_day(t, at_least, {inset})

    clash_day = open_day(2)
    half_term = demo_half_term(t)[0]                    # a Monday 6–7 weeks out (common.demo_calendar)
    tomorrow = d(1)

    doc = empty_doc()
    doc.update({
        "schema": SCHEMA_VERSION,
        "members": [
            {"id": "m1", "firstName": "Maya", "role": "child", "birthYear": birth_year_for_age(7, t),
             "sizes": {"clothing": "7-8", "shoe": "UK 13", "checked": iso(d(-60))},
             "dietary": ["vegetarian"], "allergens": ["peanuts"]},
            {"id": "m2", "firstName": "Leo", "role": "child", "birthYear": birth_year_for_age(4, t),
             "sizes": {"clothing": "4-5", "shoe": "UK 10", "checked": iso(d(-200))},
             "dietary": [], "allergens": []},
            {"id": "m3", "firstName": "Sam", "role": "adult", "birthYear": birth_year_for_age(38, t),
             "dietary": [], "allergens": []},
            {"id": "m4", "firstName": "Alex", "role": "adult", "birthYear": birth_year_for_age(37, t),
             "dietary": [], "allergens": ["milk"]},
        ],
        "pets": [{"id": "p1", "name": "Biscuit", "species": "dog",
                  "food": "Harrowmere Paws Adult Kibble 12kg",
                  "treatments": [{"kind": "flea", "intervalWeeks": 4, "last": iso(d(-26))},
                                 {"kind": "worming", "intervalWeeks": 12, "last": iso(d(-40))}],
                  "vaccines": [{"name": "booster", "due": iso(d(20))}]}],
        "checkups": [
            {"id": "c1", "memberId": "m1", "kind": "dental", "intervalMonths": 6,
             "lastDone": iso(months(-7)), "bookedFor": None, "provider": "dental"},
            {"id": "c2", "memberId": "m2", "kind": "dental", "intervalMonths": 6,
             "lastDone": iso(months(-5)), "bookedFor": None, "provider": "dental"},
            {"id": "c3", "memberId": "m3", "kind": "eye", "intervalMonths": 24,
             "lastDone": iso(months(-23)), "bookedFor": None, "provider": "eyecare"},
        ],
        "vehicles": [{"id": "v1", "label": "Family car", "motDue": iso(d(25)),
                      "serviceDue": iso(d(25)), "taxDue": iso(d(95))}],
        "home": [{"id": "h1", "kind": "boiler_service", "intervalMonths": 12,
                  "lastDone": iso(months(-12) - timedelta(days=5)), "provider": "home_services"},
                 {"id": "h2", "kind": "smoke_alarm_test", "intervalMonths": 1,
                  "lastDone": iso(d(-10)), "provider": None}],
        "renewals": [
            {"id": "r1", "kind": "car_insurance", "provider": "Car insurer", "endDate": iso(d(23)),
             "annualP": 61200, "lastYearP": 54800},
            {"id": "r2", "kind": "broadband", "provider": "Broadband provider", "endDate": iso(d(40)),
             "annualP": 43200, "lastYearP": 39600},
            {"id": "r3", "kind": "home_insurance", "provider": "Home insurer", "endDate": iso(d(150)),
             "annualP": 32000, "lastYearP": 30500},
        ],
        "documents": [
            {"id": "d1", "memberId": "m4", "kind": "passport", "expires": months(5).strftime("%Y-%m")},
            {"id": "d2", "memberId": "m1", "kind": "passport", "expires": months(30).strftime("%Y-%m")},
        ],
        "schemes": [{"id": "s1", "name": "Childcare scheme reconfirmation", "next": iso(d(10)),
                     "intervalMonths": 3}],
        "events": [
            {"id": "e1", "date": iso(pe_day), "start": None, "end": None, "title": "PE kit",
             "memberId": "m1", "kind": "kit", "source": "school_letter", "recurring": "weekly"},
            {"id": "e2", "date": iso(tomorrow), "start": "14:00", "end": "16:00",
             "title": "Birthday party at the soft play", "memberId": "m1", "kind": "other", "source": None, "recurring": None},
            {"id": "e3", "date": iso(open_day(6)), "start": "08:45", "end": None,
             "title": "Non-uniform day (£1)", "memberId": "m1", "kind": "payment",
             "source": "school_letter", "recurring": None, "amountP": 100},
            {"id": "e4", "date": iso(clash_day), "start": "14:00", "end": "17:00",
             "title": "Sam: client visit", "memberId": "m3", "kind": "other", "source": None,
             "recurring": None},
            {"id": "e5", "date": iso(clash_day), "start": "13:00", "end": "18:00",
             "title": "Alex: late shift", "memberId": "m4", "kind": "other", "source": None,
             "recurring": None},
            {"id": "e6", "date": iso(next_school_day(t, 9)), "start": "10:30", "end": "10:45",
             "title": "Flu spray at nursery", "memberId": "m2", "kind": "appointment",
             "source": None, "recurring": None},
        ],
        "tasks": [
            {"id": "t1", "title": "Return trip consent slip", "due": iso(d(-1)), "memberId": "m1",
             "status": "open", "source": "school_letter"},
            {"id": "t2", "title": "Pay for the museum trip on ParentPay (£12.50)", "due": iso(d(3)),
             "memberId": "m1", "status": "open", "source": "school_letter", "amountP": 1250},
            {"id": "t3", "title": "Buy a card for Grandma", "due": iso(d(9)), "memberId": None,
             "status": "open", "source": None},
        ],
        "clubs": [
            {"id": "k1", "memberId": "m1", "title": "Brownies", "weekday": "Wed",
             "start": "17:30", "end": "19:00", "kit": "Brownies uniform"},
            {"id": "k2", "memberId": "m1", "title": "Swimming", "weekday": "Sat",
             "start": "09:00", "end": "09:45", "kit": "Swimming bag"},
            {"id": "k3", "memberId": "m2", "title": "Tots football", "weekday": "Sat",
             "start": "10:00", "end": "10:45", "kit": "Football boots"},
        ],
        "schoolTerms": [
            {"kind": "inset", "date": iso(inset)},
            {"kind": "half_term", "from": iso(half_term), "to": iso(half_term + timedelta(days=4))},
        ],
        "bins": [
            {"kind": "recycling", "weekday": weekday(tomorrow), "everyWeeks": 2, "anchor": iso(tomorrow)},
            {"kind": "general", "weekday": weekday(d(4)), "everyWeeks": 1, "anchor": iso(d(4))},
        ],
        "availability": [
            *({"weekday": wd, "from": "15:30", "to": "18:00"} for wd in ("Mon", "Tue", "Wed", "Thu", "Fri")),
            {"weekday": "Sat", "from": "09:00", "to": "12:00"},
        ],
        "pantry": ["pasta", "rice", "tinned tomatoes", "onions", "garlic", "olive oil"],
        "chores": [
            {"id": "ch1", "memberId": "m1", "title": "Feed Biscuit", "valueP": 50,
             "doneDates": [iso(day) for day in _this_week_so_far(t)]},
            {"id": "ch2", "memberId": "m1", "title": "Tidy bedroom", "valueP": 100, "doneDates": []},
            {"id": "ch3", "memberId": "m2", "title": "Put toys away", "valueP": 20,
             "doneDates": [iso(day) for day in _this_week_so_far(t)[:2]]},
        ],
        "medicines": [{"id": "md1", "memberId": "m2", "label": "Antibiotic (as prescribed)",
                       "times": ["08:00", "20:00"], "from": iso(d(-1)), "to": iso(d(5))}],
        "money": {"budgets": {"weeklySpendP": 45000, "weeklyGroceriesP": 9000, "weeklyEatingOutP": 3000},
                  "transactions": _transactions(t), "meters": _meters(t), "overrides": {}},
        "occasions": [
            {"id": "o1", "kind": "birthday", "who": "Grandma", "date": iso(d(12)), "budgetP": 3000,
             "ideas": [], "status": "idea"},
            {"id": "o2", "kind": "birthday", "who": "Leo", "date": iso(d(75)), "budgetP": 6000,
             "ideas": ["Balance bike"], "status": "idea"},
        ],
        "trips": [{"id": "tr1", "title": "Easter in Norfolk", "from": iso(d(120)), "to": iso(d(127)),
                   "packing": []}],
        "bookings": [],
    })
    validate_doc(doc)
    return doc


def _this_week_so_far(t: date) -> list[date]:
    start = week_start(t)
    return [start + timedelta(days=i) for i in range((t - start).days + 1)]


def _transactions(t: date) -> list[dict[str, Any]]:
    txs: list[dict[str, Any]] = []

    def add(day: date, desc: str, pence: int) -> None:
        txs.append({"date": day.isoformat(), "desc": desc, "amountP": pence})

    for k in range(4, 0, -1):                     # monthly, oldest first; last one ≤ today
        day = add_months(t, -k + 1) - timedelta(days=3)
        add(day, "NETFLIX.COM", -1299 if k == 1 else -1099)          # price rise
        add(day - timedelta(days=5), "DISNEY PLUS", -899)
        add(day - timedelta(days=9), "AMAZON PRIME*VIDEO", -899)       # duplicate streaming
        add(day - timedelta(days=11), "SPOTIFY P1A2B3", -1999)
        add(day - timedelta(days=1), "OCTOPUS ENERGY DD", -14500)
        add(day - timedelta(days=2), "BT GROUP PLC", -3600)
        add(day - timedelta(days=6), "EE LIMITED", -2000)
        add(day - timedelta(days=8), "LITTLE NEST NURSERY", -48000)
        add(day - timedelta(days=14), "SALARY ACME CO", 285000)
    for w in range(13, -1, -1):                   # weekly groceries and odds
        day = t - timedelta(days=7 * w)
        add(day, "TESCO STORES 2231", -(7800 + (w % 4) * 650))
        if w % 3 == 0:
            add(day - timedelta(days=2), "GREGGS", -645)
        if w % 2 == 0:
            add(day - timedelta(days=1), "UBER EATS", -2350)
    add(t - timedelta(days=1), "HARROWMERE LARDER", -2140)
    txs.sort(key=lambda tx: tx["date"])
    return [tx for tx in txs if tx["date"] <= t.isoformat()]


def _meters(t: date) -> list[dict[str, Any]]:
    readings = [(-90, 22950), (-60, 23230), (-30, 23500), (0, 23880)]   # last month up ~41%
    return [{"kind": "electricity", "date": (t + timedelta(days=offset)).isoformat(), "reading": value}
            for offset, value in readings]
