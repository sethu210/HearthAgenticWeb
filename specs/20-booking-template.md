# 20 · Booking template

Status: **ready** (revised 2026-11-28 for the Neuro SAN server build, T-003; implementation notes added 2026-11-29, T-300).
Source: `partners/booking/`. Used by partners whose `kind` includes `booking` (PTN-REG).
A site is the template plus `partners/sites/<id>/site.json`, `theme.css` and optional `overrides/`.

Retired IDs: ~~BKG-ACT-003/004~~ (page and bridge `book_slot`), ~~BKG-ACT-006~~ (bridge store), ~~BKG-PAGE-002~~ (runtime mount).

## BKG-DATA: Site data contract (`site.json`)

**BKG-DATA-001** (MUST) `site.json` holds:

```jsonc
{
  "id": "dental",
  "name": "Harrowmere Family Dental",
  "tagline": "Friendly family dentistry",
  "businessKind": "dental practice",
  "slotKind": "appointment",                 // appointment | session | stay
  "address": "Fictional address, Harrowmere", "phone": "01632 960101", "email": "hello@dental.example",
  "hours": [{ "weekday": "Mon", "open": "08:30", "close": "17:30" }],
  "closedDates": ["2026-12-25", "2026-12-26"],
  "categories": [{ "id": "child", "label": "Child (under 18)" }, { "id": "adult", "label": "Adult" }],
  "services": [{
    "id": "check_up", "name": "Check-up", "durationMin": 20,
    "pricesP": { "child": 0, "adult": 2950 },
    "categories": ["child", "adult"],
    "resources": ["dr_patel", "dr_hughes"],
    "session": null,   // { "capacity": 12, "sessions": [{weekday,start,end}], "courseWeeks": 10, "ageMin": 4, "ageMax": 11 }
    "stay": null,      // { "units": [{id,name,sleeps}], "minNights": 2, "maxNights": 14, "changeoverDays": ["Fri","Mon"] }
    "notes": "Bring a list of any medicines."
  }],
  "resources": [{ "id": "dr_patel", "label": "Dr Priya Patel" }],
  "policies": [{ "title": "Cancellations", "text": "…24 hours' notice…" }],
  "rules": { "bookAheadDays": 28, "minNoticeHours": 2, "maxPerBooking": 1 },
  "cannotDo": ["orthodontics or braces", "cosmetic whitening", "home visits"],
  "sampleQueries": ["What does a check-up cost for a child?", "…", "Can you do braces?"],
  "seedBusyRate": 0.35
}
```

- AC: `build.py --check` validates every `site.json` and reports each problem. The validator is declarative Python in `partners/booking/site.py`, not a JSON-schema file: the project has no `jsonschema` dependency and adding one for a single file wasn't worth it (changed in T-300). It refuses unknown keys.
- Also allowed (T-300):
  - an optional `demoNote` shown under the price table (PTN-1: "Demo prices");
  - a per-service `slotKind`, which overrides the site's (Paws has stays and appointments);
  - `stay.checkIn` / `stay.checkOut` (default 16:00 / 10:00).
- The validator also enforces PLT-DEMO-002: the phone is in `01632 960xxx` and the email uses an example domain.
- Also allowed (T-701): `session.onDates: "demo_school_closures"`, which runs the session only on the demo's INSET and half-term days (`common/demo_calendar.py`); and a per-service `childcare: true`, which hold status reports so Hearth can add a childcare event.
- A booking+shop site's `site.json` may have a `shop` section (read by the shop template); any other site with one is refused (T-703).
- The first sentence lists numbered services once ("Swimming lessons, stage 1".."5" become "swimming lessons") so it has no digits (PLT-NET-005).

**BKG-DATA-002** (MUST) Slot generation is deterministic, using a seeded PRNG keyed by site id, date and resource, so tests are stable. Slots are generated relative to today, in Europe/London.

**BKG-DATA-003** (MUST) Slot kinds (slot ids are readable, so they can be re-checked without storing slots: `<serviceId>.<date>.<HHMM>.<resourceId>` for an appointment, `<serviceId>.<date>.<HHMM>` for a session, `<serviceId>.<date>.<nights>n.<unitId>` for a stay):
- `appointment`: `{slotId, date, start, end, resourceId}`, stepping by `durationMin` from opening time; a slot may end exactly at closing. Busy seed slots are 30-minute blocks per resource, busy with probability `seedBusyRate`. Holds and bookings block any overlapping time on the same resource, whichever service made them.
- `session`: a fixed session with `capacity` and `placesLeft`. A course books all `courseWeeks` sessions; `placesLeft` is the lowest across them, and a course with a closed date in it is not offered. Each hold or booking takes one place, so a session can have several active holds up to its capacity.
- `stay`: a unit, a check-in date and a number of nights, with availability per night. Check-in must fall on a changeover day.

**BKG-DATA-004** (MUST) State lives in `data/partners/<id>.db`, with tables `holds` and `bookings`. Busy seed slots are computed, not stored.

## BKG-PAGE: Pages (`partners/booking/web/`)

**BKG-PAGE-001** (MUST) The main page has:
- the demo banner (PLT-DEMO-001) and a hero;
- a services and prices table (per category);
- opening hours and policies;
- a booking panel: service → category → date range → slot list → details form (name, email, optional phone, notes ≤ 200) → confirm;
- a confirmation panel with the reference;
- "Find my booking": a reference and last name show the booking, and Cancel asks for confirmation;
- an "Ask <name>" chat panel, which works only while the server is up. The page works without it.

**BKG-PAGE-003** (MUST) The confirm page, `/confirm?hold=<holdId>`:
- It shows the hold (service, date, time, resource, price, policies) and the time left before it expires.
- It has the details form (as BKG-PAGE-001) and two buttons: "Book this appointment" and "Don't book".
- An expired or unknown hold shows "This hold has expired. Ask again for a new time." with no form.

## BKG-OPS: Engine (`partners/booking/engine.py`)

**BKG-OPS-001** (MUST) Functions:
- `get_info(site)`;
- `find_slots(site, db, serviceId, category, fromDate, toDate, earliest?, latest?, nights?, max?, age?)`;
- `check_booking(site, db, args)`, which is read-only;
- `hold(site, db, args)`;
- `confirm_hold(site, db, holdId, details)` and `decline_hold(db, holdId)`;
- `book(site, db, args)`, the page's direct booking;
- `lookup(db, ref, lastName)` and `cancel(db, ref, lastName)`;
- `hold_status(db, holdId)`.

**BKG-OPS-002** (MUST) Refusal conditions, each with its own reason. The reason codes (T-301) are: `unknown_service`, `category_not_allowed`, `bad_date`, `bad_range`, `range_too_long`, `bad_time`, `bad_max`, `date_out_of_range`, `slot_unavailable`, `too_little_notice`, `closed_date`, `bad_nights`, `nights_out_of_range`, `not_changeover_day`, `no_places_left`, `age_required`, `bad_age`, `age_out_of_range`, `bad_name`, `bad_email`, `bad_phone`, `notes_too_long`, `bad_price`, `price_changed`, `hold_unknown`, `hold_expired`, `hold_used`, plus `not_found` and `already_cancelled` for "Find my booking". A wrong last name and an unknown reference give the same `not_found`, so references can't be probed. An optional argument sent as `null` counts as not given (neuro-san sends `null` for omitted parameters; seen live in T-304).
- unknown service;
- category not allowed for the service;
- date outside `bookAheadDays`;
- slot taken or unknown, which includes a slot already held;
- less than `minNoticeHours` notice;
- closed date;
- `stay`: nights outside min/max, or check-in not on a changeover day;
- `session`: no places left, or `age` outside `ageMin`/`ageMax`;
- details: name 1–60, email shape, phone 10–13 digits if given;
- `expectedPriceP` mismatch;
- hold expired, unknown or already used.

**BKG-OPS-003** (MUST) References use the format `<PREFIX>-<4 digits>` (prefix from PTN-REG) and are unique per site database.

**BKG-OPS-004** (MUST) Holds:
- `{holdId: 128-bit random, slot, serviceId, category, priceP, createdAt, expiresAt = +10 min, status: held|confirmed|declined|expired}`;
- at most one active hold per slot;
- expiry is evaluated lazily on every read.

`hold_status` returns `{status, ref?, summary}` plus the slot facts the confirm page shows (service, date, times, resource or unit, price, `expiresAt`, `secondsLeft`), and no personal details. A confirmed hold stays `confirmed` after its 10 minutes.

## BKG-API: Partner gateway REST

**BKG-API-001** (MUST) Routes:
- `GET /api/info`;
- `POST /api/slots`;
- `POST /api/book`, the page's own form;
- `GET /api/holds/{holdId}` (status);
- `POST /api/holds/{holdId}/confirm` (details) and `POST /api/holds/{holdId}/decline`;
- `POST /api/lookup` and `POST /api/cancel`;
- `POST /api/chat`.

They follow PLT-SEC. `GET /api/holds/{holdId}` is also called by Hearth's gateway server to server. It knows only the 128-bit id and gets no personal data.

## BKG-ACT: Coded tools (generic in `partners/booking/coded_tools/`, per-site shims in `build/`)

| ID | Tool | Effect | Args (bounded, enums from `site.json`) | Returns |
| --- | --- | --- | --- | --- |
| **BKG-ACT-001** | `get_business_info` | read | none | Services with prices (pence and label) per category, hours, closed dates in range, policies, address, phone, `pageUrl`, today |
| **BKG-ACT-002** | `find_slots` | read | `serviceId`, `category`, `fromDate`, `toDate` (≤ 28-day range), `earliest?`, `latest?`, `nights?` 1–14, `age?` 0–17, `max?` 1–20 (default 10) | `{slotId, dateIso, dateLabel, start, end, resourceLabel?, placesLeft?, priceP, priceLabel}` |
| **BKG-ACT-005** | `hold_slot` | write (expires) | `slotId`, `serviceId`, `category`, `expectedPriceP`, `age?` | `{ok, holdId, summary, priceLabel, confirmUrl, expiresLabel}` or `{ok:false, reason}`. It runs `check_booking` first. |

- AC:
  - REST `/api/slots` and the `find_slots` tool return identical results for the same args and day;
  - the assistant calls `find_slots` once per request with the default `max` and offers at most 10 slots, earliest first. Added 2026-12-04 (T-008): paging for "all" slots took 5 calls and a 40-slot answer that every later agent copied, about 60 s of a 99 s turn;
  - no tool schema has `name`, `email`, `phone` or `address`;
  - no tool result contains typed personal details;
  - every BKG-OPS-002 condition has a refusal test.

## BKG-NET: Partner network (template `partners/booking/network.hocon.tmpl`)

The template uses `@KEY@` placeholders like Hearth's network, filled by `partners/booking/network.py`. There is no Jinja dependency (changed from `.j2` in T-304). Limits: `max_execution_seconds` 60, `max_steps` 20 (PLT-NET-006).

**BKG-NET-001** (MUST) There is one LLM agent, `<frontAgent>` (e.g. `harrowmere_dental_assistant`), plus the three tool agents. Its instructions, in order:
1. "You are the assistant for <name>, a fictional <businessKind> in Harrowmere, helping with <service names>."
2. The grounding block, plus "You cannot help with: <cannotDo>."
3. "When another site's assistant asks, answer with free slots and prices. Place a hold only on the exact slot it names, and return the hold id, summary, price and confirm link exactly as the tool gave them."
4. "You never complete a booking. A person confirms on this site's page."

It calls no other networks.

**BKG-NET-002** (MUST) Sample queries come from `site.json` `sampleQueries` (4–5, one declined). Example for dental:
- "What does a check-up cost for a child?"
- "Any check-up slots after 3:30pm next week?"
- "Hold the first free hygienist slot on Monday for an adult."
- "Can you do braces?" (declined)

## BKG-TEST

**BKG-TEST-001** (MUST) Template tests run against every booking site's data (parametrised over `site.json` files). They cover:
- slot boundaries (opening and closing edges, notice hours, the book-ahead limit, closed dates);
- `session` capacity at 0 and 1 places left, and age bounds;
- `stay` min/max nights and changeover;
- price per category;
- each refusal;
- the hold lifecycle (expiry, double hold, confirm, decline, reuse);
- REST and tool parity;
- no personal data in tool results or hold status.
