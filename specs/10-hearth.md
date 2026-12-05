# 10 · Hearth (the hub)

Status: **ready** (revised 2026-11-28 for the Neuro SAN server build, T-003; Phase 1 and Phase 2 (T-200) notes added 2026-11-28; Phase 4 and 5 notes 2026-11-29).
Site id `hearth` · network `hearth_family_hub` on server `hearth` (:8200) · front agent `hearth_assistant` · gateway `http://127.0.0.1:8080`.

Retired IDs:
- ~~HUB-NET-006~~ (link_labels);
- ~~HUB-LINK-001/002~~ (replaced by ARC-TOP-002 and ARC-PARTNER);
- ~~HUB-PRIV-002~~ (runtime consent card);
- ~~HUB-SITEJS-001..003~~ (replaced by HUB-CHAT).

## HUB-ARCH: Structure

**HUB-ARCH-001** (MUST) Hearth is one page (`hearth/web/index.html`) with module sections reached by in-page navigation: Today, Calendar, Money, Family, Occasions, Assistant, Privacy and Settings.

**HUB-ARCH-002** (MUST) Code layout:

```text
hearth/
  gateway.py           # FastAPI app: static web/, REST (api.py), /api/chat proxy, hold watcher
  api.py               # REST routes over ops (HUB-OPS)
  ops.py               # the HUB-OPS-002 functions; REST routes and coded tools both call them
  store.py             # SQLite persistence: load/save/export/import/delete, undo
  seed.py              # demo family, dates relative to today
  schema.py            # HUB-DATA-001 validation (import, update_record)
  tools.py             # HearthTool base: household from sly_data, errors -> internal_error, JSON text out
  relay.py             # partner_call relay (ARC-PARTNER-001); the receipt is ops.append_receipt
  watcher.py           # hold watcher (ARC-HITL-003), run by the gateway
  logic/  dates.py briefing.py kit.py clashes.py free_slots.py money.py renewals.py ics.py meters.py chores.py feed.py
  coded_tools/hearth_family_hub/hearth_tools.py   # thin CodedTool wrappers (HUB-ACT)
  coded_tools/hearth_reminders/    # ARC-REM
  networks/hearth_family_hub.hocon  networks/hearth_reminders.hocon
  web/  index.html  styles.css  js/app.js  js/api.js  js/dom.js  js/modules/*.js
        # chat panel: common/web/chat.js (shared with partners; renders cards, raises chat:changes)
tests/hearth/
```

**HUB-ARCH-003** (MUST) The page is fully usable with the neuro-san server stopped (ARC-CHAT-003). Every module renders and every form works through REST.
- AC: with the `hearth` server down, the gateway tests for every REST route pass, and the chat panel shows "Assistant offline".

## HUB-DATA: Household record

**HUB-DATA-001** (MUST) State is stored in SQLite (`data/hearth.db`, table `household(id TEXT PRIMARY KEY, doc TEXT, version INTEGER)`) as one JSON document per household. Local hosting has one household, `id = "default"`. The document is:

```jsonc
{
  "schema": 1,
  "version": 0,                       // +1 on every change
  "members": [{ "id": "m1", "firstName": "Maya", "role": "child",   // adult | child
                "birthYear": 2019, "sizes": { "clothing": "7-8", "shoe": "UK 13",
                "checked": "2026-09-01" }, "dietary": ["vegetarian"], "allergens": ["peanuts"] }],
  "pets": [{ "id": "p1", "name": "Biscuit", "species": "dog",
             "treatments": [{ "kind": "flea", "intervalWeeks": 4, "last": "2026-11-01" }],
             "vaccines": [{ "name": "booster", "due": "2027-01-15" }], "food": "Harrowmere Paws Adult Kibble 12kg" }],
  "checkups": [{ "id": "c1", "memberId": "m1", "kind": "dental", "intervalMonths": 6,
                 "lastDone": "2026-03-10", "bookedFor": null, "provider": "dental" }],
  "vehicles": [{ "id": "v1", "label": "Family car", "motDue": "2027-02-10", "serviceDue": "2027-02-10", "taxDue": "2027-03-01" }],
  "home": [{ "id": "h1", "kind": "boiler_service", "intervalMonths": 12, "lastDone": "2025-12-02", "provider": "home_services" }],
  "renewals": [{ "id": "r1", "kind": "car_insurance", "provider": "…", "endDate": "2026-12-21",
                 "annualP": 61200, "lastYearP": 54800 }],
  "documents": [{ "id": "d1", "memberId": "m2", "kind": "passport", "expires": "2027-06" }],
  "schemes": [{ "id": "s1", "name": "Childcare scheme reconfirmation", "next": "2026-12-15", "intervalMonths": 3 }],
  "events": [{ "id": "e1", "date": "2026-12-04", "start": "08:45", "end": null, "title": "Non-uniform day (£1)",
               "memberId": "m1", "kind": "school", "source": "school_letter", "recurring": null }],
  "tasks": [{ "id": "t1", "title": "Return trip consent slip", "due": "2026-12-02",
              "memberId": "m1", "status": "open", "source": "school_letter" }],
  "clubs": [{ "id": "k1", "memberId": "m1", "title": "Brownies", "weekday": "Wed", "start": "17:30", "end": "19:00" }],
  "schoolTerms": [{ "kind": "inset", "date": "2026-12-04" }, { "kind": "half_term", "from": "2027-02-15", "to": "2027-02-19" }],
  "bins": [{ "kind": "recycling", "weekday": "Tue", "everyWeeks": 2, "anchor": "2026-11-24" }],
  "availability": [{ "weekday": "Thu", "from": "15:30", "to": "18:00" }],
  "pantry": ["pasta", "rice", "tinned tomatoes", "onions"],
  "chores": [{ "id": "ch1", "memberId": "m1", "title": "Feed Biscuit", "valueP": 50, "doneDates": [] }],
  "medicines": [{ "id": "md1", "memberId": "m1", "label": "Antibiotic (as prescribed)", "times": ["08:00","20:00"], "from": "2026-11-27", "to": "2026-12-03" }],
  "money": { "budgets": { "weeklySpendP": 45000, "weeklyGroceriesP": 9000 },
             "transactions": [{ "date": "2026-11-20", "desc": "NETFLIX.COM", "amountP": -1299, "category": "subscriptions" }],
             "meters": [{ "kind": "electricity", "date": "2026-11-01", "reading": 23810 }] },
  "occasions": [{ "id": "o1", "kind": "birthday", "who": "Grandma", "date": "2027-01-09", "budgetP": 3000, "ideas": [], "status": "idea" }],
  "trips": [{ "id": "tr1", "title": "Easter in Norfolk", "from": "2027-04-03", "to": "2027-04-10", "packing": [] }],
  "bookings": [{ "id": "b1", "provider": "dental", "ref": "HFD-4821", "summary": "Check-up, Thu 10 Dec 16:15", "date": "2026-12-10" }],
  "receipt": [],                     // HUB-PRIV
  "undo": []                         // last 20 reversible changes (HUB-OPS-003)
}
```

Phase 1 notes (T-101, 2026-11-28). The validator is `hearth/schema.py`, and these refine the example above:
- `money.overrides` maps a normalised payee to a category (HUB-LOGIC-006).
- `clubs[].kit` (optional) names the kit to pack, e.g. "Swimming bag" (HUB-LOGIC-002).
- `events[].kind` is `school | kit | payment | appointment | childcare | club | birthday | other`, `recurring` is `null | "weekly"`, and events and tasks may carry `amountP`.
- `trips[].packing` is `[{item, memberId?, packed}]`.
- A `digests(household_id, at, text)` table holds ARC-REM-001 digests.
- Unknown keys are refused anywhere in the document, which is how HUB-DATA-002 is enforced.

**HUB-DATA-002** (MUST NOT) Hearth stores NHS numbers, full dates of birth, addresses, phone numbers, school names, document numbers, raw bank files, or account or sort codes. Input forms do not offer these fields.

**HUB-DATA-003** (MUST) Settings offers:
- **Export**: a JSON download.
- **Import**: JSON, validated against `schema.py`. Invalid input is refused with a reason.
- **Load demo family**.
- **Delete all household data**: a confirm dialog, then the row, receipt, digests and chat sessions are deleted.

**HUB-DATA-004** (MUST) First run with no data offers "Start empty" or "Load demo family". The seed (`hearth/seed.py`) is a fictional family: 2 adults (Sam, Alex), 2 children (Maya, 7; Leo, 4), a dog (Biscuit). Seeded dates are **relative to today**, so the demo always shows overdue and upcoming items.
- Demo letter (2026-12-04): `seed.demo_letter(today)` gives the step 3 school letter, printed by `demo_reset.py`. Its items (class assembly, library books, nut-free bake sale) are not in the seed and fall on school days with no seeded event and no INSET day. Why: the old sample repeated the seed's non-uniform day and consent slip with fixed dates, so a live run found "already covered" and a date mix-up instead of adding items.

## HUB-OPS: Operations (`store.py` + `api.py`)

**HUB-OPS-001** (MUST) Every change goes through one store function. It validates, mutates, increments `version` and saves in a single SQLite transaction. It returns `{ok:true, version, …}` or `{ok:false, reason, field}`. REST routes and coded tools both call these functions, and the page re-renders from the REST response.

**HUB-OPS-002** (MUST) Functions: `get_overview`, `get_records(section)`, `find_free_slots(args)`, `add_timeline_items(items)`, `update_record(args)`, `get_money_summary(args)`, `import_transactions_csv(text)`, `undo(change_id)`, plus the CRUD functions used by the forms.

**HUB-OPS-003** (MUST) Assistant-made changes (`add_timeline_items`, `update_record`) record an undo entry and show a toast "Added 3 items · Undo". Every added item has a visible delete button.
- A toast with Undo stays until the parent dismisses it (×), because it is the only way to undo (PLT-A11Y-001, WCAG 2.2.1; found in T-802). Other toasts go after 5 s, but not while focus is inside them.
- AC: after `add_timeline_items`, `undo(id)` restores the previous state exactly (deep-equal, version aside).
- Undo entries store the changed records' before and after values. Undo is refused (`changed_since`) if a record changed again later. Page edits are undoable too; CSV imports, import, demo and delete-all are not.
- Page-only ops for `/api/update` (not exposed to the assistant): `task_done`, `task_reopen`, `chore_undone`.

## HUB-LOGIC: Pure logic (`hearth/logic/`, unit-tested, no I/O)

| ID | Function | Behaviour |
| --- | --- | --- |
| **HUB-LOGIC-001** | `briefing(state, today)` | Returns sorted items `{severity: overdue\|soon\|info, kind, title, dueIso, dueLabel, memberId?, action?}`: overdue check-ups (lastDone + interval < today, not booked); renewals ending ≤ 30 days; MOT/service/tax ≤ 30 days; home maintenance due; pet treatments due ≤ 7 days; vaccines ≤ 30 days; documents expiring ≤ 6 months; scheme reconfirmations ≤ 14 days; sizes not checked in > 180 days; events and tasks today/tomorrow; bins tomorrow; INSET/half-term days within 14 days with no childcare event (holiday gap); occasions ≤ 21 days; subscription findings (HUB-LOGIC-005). |
| **HUB-LOGIC-002** | `kitForDay(state, dateIso)` | Per child: events with `kind: "kit"` plus clubs that day, e.g. "PE kit", "Swimming bag". |
| **HUB-LOGIC-003** | `clashes(state, fromIso, toIso)` | Overlapping events/clubs per member, and moments when every adult is busy during a child's pickup window. |
| **HUB-LOGIC-004** | `freeSlots(state, candidates, memberId)` | Filters candidate slots `{date,start,end}`: keep a slot when it lies inside an adult availability window that weekday **and** doesn't overlap the member's events, clubs or school hours (default 08:45–15:15 on term weekdays, not INSET/half term) **and**, for a child, at least one adult has no event or club at that time (reason `no_adult_free`; added 2026-12-04, T-809: live runs offered slots while both adults were out). Each result carries `reasonsRemoved` for dropped slots. |
| **HUB-LOGIC-005** | `money.parseCsv(text)` | Accepts common UK bank CSV exports: detects date (`DD/MM/YYYY` or ISO), description, amount (single signed column or paid-in/paid-out). Keeps only `{date, desc, amountP}`. Refuses with a reason when the columns can't be detected. |
| **HUB-LOGIC-006** | `money.categorise(tx)` | Rule table (keywords → category: groceries, subscriptions, energy, broadband, mobile, insurance, transport, eating_out, childcare, other). The user can override per description. |
| **HUB-LOGIC-007** | `money.recurring(txs)` | Finds payments from the same normalised payee repeating at ~monthly (25–35 days) or ~yearly intervals in ≥ 2 occurrences. Returns `{payee, cadence, lastP, prevP, priceRise: lastP>prevP, duplicates}`. Flags 2+ similar subscriptions in the same category. |
| **HUB-LOGIC-008** | `money.weekly(txs, budgets, weekStartIso)` | Spend by category vs budget for the week (Mon–Sun). |
| **HUB-LOGIC-009** | `renewals.radar(state, today)` | For renewals ≤ 45 days: days left, `annualP` vs `lastYearP` change, and a checklist: get 2 quotes, check auto-renew, ask for a loyalty price. |
| **HUB-LOGIC-010** | `ics.build(items, alarms=[7d,1d])` | RFC 5545 VCALENDAR with VEVENT + VALARM, `TZID=Europe/London`, stable UIDs (`<id>@hearth`). |
| **HUB-LOGIC-011** | `meters.trend(readings)` | Usage per day between readings; flags a > 25% rise against the previous period. |
| **HUB-LOGIC-012** | `chores.tally(state, weekStartIso)` | Pocket money per child for the week. |

- Notes (T-104/T-105):
  - Documents count from the last day of the expiry month.
  - Check-ups with no `lastDone` count as overdue.
  - CSV descriptions have runs of 6+ digits masked as "…", so account numbers, sort codes and card numbers are not stored (HUB-DATA-002).
  - "Similar" subscriptions (HUB-LOGIC-007) means the same group (video streaming, music streaming, cloud storage) or both broadband. The briefing shows one item per group.
- AC (all): unit tests cover every boundary in the table, e.g. renewal at 30 vs 31 days; a slot touching the availability edge; a 25- vs 36-day interval; `DD/MM/YYYY` vs ISO; a CSV with paid-in/paid-out columns.

## HUB-UI: Modules

**HUB-UI-001: Today.**
- The briefing list (HUB-LOGIC-001) with severity styling and a per-item action (e.g. "Ask assistant to book", "Mark done").
- Today's kit per child, medicines today and the chores checklist.
- The latest daily digest (ARC-REM-001), when there is one: one line per item, with the time it was written (T-603). Hidden until a digest exists.
- A "Brief me" button, which sends "Give me a short prioritised plan for today and this week." to the assistant.

**HUB-UI-002: Calendar.**
- A 14-day agenda (events, clubs, bins, medicines, bookings) with clash markers (HUB-LOGIC-003).
- Add, edit and delete events, and a school terms editor.
- "Export reminders (.ics)".

**HUB-UI-003: Money.**
- CSV import: paste or upload a file, parsed by the gateway, with a preview before saving. The raw file is not stored.
- Weekly spend vs budget.
- A subscriptions table with price-rise and duplicate flags.
- A bills calendar, the renewal radar, and meter readings with trend.

**HUB-UI-004: Family.**
- Members: first name, role, birth year, sizes with "last checked", dietary needs, and allergens from the UK 14 list.
- Pets, check-ups, vehicles and home maintenance.
- Documents (kind and expiry month) and schemes.

**HUB-UI-005: Occasions.**
- Birthdays and events with a budget and a status: idea → chosen → bought → wrapped → given.
- Trips with packing lists per member, generated by the assistant or from a default list.

**HUB-UI-006: Assistant.**
- The heading is "Ask Hearth", above a chat panel (`js/chat.js`) that streams progress and the answer (ARC-CHAT).
- It renders cards (HUB-CHAT-002) and shows an Undo toast for assistant writes.
- The privacy line (PLT-PRIV-002) sits next to the panel.

**HUB-UI-007: Privacy.**
- The privacy receipt (HUB-PRIV) and the AI provider host.
- What is stored, the "Allowed partners" switches, and export and delete.

## HUB-ACT: Coded tools (`hearth/coded_tools/hearth_family_hub/`)

Each tool gets `household_id` from `sly_data` (ARC-NET-004), never from args. The total description text of all tools available to one agent is ≤ 7,000 characters.

Phase 2 notes (T-200/T-202, 2026-11-28):
- The household is checked before the args, so an unknown or missing `household_id` always gives `no_household`.
- Tools return JSON text (not a Python dict repr).
- neuro-san rejects a coded tool whose `parameters` has no properties. So `get_household_overview` takes one optional `reason` string, which it ignores.
- The `sly_data` the gateway sends reaches coded tools on the front agent and on specialists (verified on a live server).
- HUB-ACT-003 VERIFY resolved: schemas are fixed when the HOCON loads, so `memberId` is a string ≤ 10 checked in code.

**HUB-ACT-001 `get_household_overview`** (read, no args). It returns:
- today (ISO and label);
- members: `{id, firstName, role, age, sizes, dietary, allergens}`;
- pets: `{id, name, species}`;
- the briefing (first 15 items);
- the next 14 days of events, clubs and tasks;
- adult availability;
- the pantry;
- budgets (labels);
- `recentHolds`: the 5 latest holds, newest first, as `{partnerName, summary, status, ref?}`, where status is `held`, `confirmed`, `declined`, `expired` or `unknown` (ARC-HITL-003). Added 2026-12-04 (T-804): in the full demo take, step 9 asked "Did that dental appointment get booked?" just after the parent declined, and the assistant said it didn't know, although Hearth had already shown that the hold was released;
- `version`.

It returns **no** transactions. The description says to call it first in any turn that needs household facts.

**HUB-ACT-002 `get_records`** (read). Args: `section` enum = `checkups | vehicles | home | renewals | documents | schemes | pets | occasions | trips | bookings | providers | money_summary | school_terms | clubs`. It returns that section.
- `providers` is the Harrowmere partner directory `{id, name, kind, services, pageUrl}`. It is built from config and partner `site.json` files at start-up, and lists only enabled partners.
- `money_summary` is the HUB-LOGIC-007/008/009 results: payees and amounts, with **no individual transactions**.

**HUB-ACT-003 `find_free_slots`** (read). Args:
- `memberId`: an enum of member ids, built at request time from the household. VERIFY: whether neuro-san accepts per-request schemas. If not, it is a string ≤ 10 that is checked in code.
- `candidates`: an array of 1–30 `{date: YYYY-MM-DD, start: HH:MM, end: HH:MM, slotId?}`.

It returns `{fits: [...], removed: [{slot, reasons}]}` via HUB-LOGIC-004. The description reads: "Pass the slots a partner offered, exactly as given."

**HUB-ACT-004 `add_timeline_items`** (write). Args: `items`, an array of 1–20 `{type: event|task, title (1–80), date (YYYY-MM-DD), start?, end?, memberId?, kind?: school|kit|payment|appointment|other, amountP?}`.
- It adds the items, records an undo entry, and returns `{ok, version, added:[ids], undoId}`.
- The description reads: "Call only when the parent asks, or after they agree to the extracted items."

**HUB-ACT-005 `update_record`** (write). Args:
- `op` enum = `checkup_done | checkup_booked | size_update | renewal_update | add_booking | occasion_update | packing_set | chore_done`;
- `id` (string ≤ 40);
- `fields`: an object with only the allowed keys per op, validated in `schema.py`.

It records an undo entry. The description lists the ops, one line each.

**HUB-ACT-006** (MUST NOT) No irreversible tools. Delete-all, import and CSV import are page-only REST routes.

**HUB-ACT-007 `booking_partner_call` / `shop_partner_call`** (read or hold). Both are the `partner_call` relay (ARC-PARTNER-001). Args:
- `partner`: an enum of the enabled booking or shop partner ids, from config at build time;
- `request`: 1–140 characters.

The relay was built in T-401; the placeholders are gone. `booking_partner_call` also takes an optional `recordId` (≤ 10 characters), the Hearth check-up the hold is for. It stays in Hearth (in `hold_watches`), so a confirmed booking can mark that check-up booked. An unknown id gives `unknown_record`.

It returns `{ok, partner, answer}`, where `answer` is the partner network's final text. If that text contains a hold, it also returns `{hold: {holdId, summary, priceLabel, confirmUrl}}`. The hold is included only after the partner confirms it is held, with the partner's own summary and price (ARC-PARTNER-001 implementation note).

- AC:
  - reads leave the stored document deep-equal;
  - writes refuse unknown ids and fields without changing anything;
  - overview and `money_summary` contain no transaction descriptions below the recurring threshold;
  - a missing or unknown `household_id` in `sly_data` gives `{ok:false, reason:"no_household"}`.

## HUB-NET: Agent network `hearth_family_hub`

**HUB-NET-001** (MUST) Agents:

| Agent | Tools | Job |
| --- | --- | --- |
| `hearth_assistant` (front) | `school_letter_reader`, `appointments_agent`, `shopping_agent`, HUB-ACT-001..005 | Talks to the parent. Answers from Hearth data; plans meals, gifts and packing; drafts emails; presents choices as cards; writes timeline items and records after the parent agrees; delegates. |
| `school_letter_reader` | none | Input: a pasted school letter. Output: one line per item, `type \| date \| time \| title \| kind \| amount \| member hint`, using UK school vocabulary (INSET, non-uniform, ParentPay, trip consent, PE kit, half term). It never invents dates and marks unclear ones "date unclear". |
| `appointments_agent` | `booking_partner_call` | Given a need ("dental check-up for 1 child aged 7, weekdays after 15:30, 1–12 Dec"), it asks the right partner for up to 10 slots in one call (T-008; the front agent filters them with `find_free_slots`, except holiday clubs, which are childcare for when the adults are busy: 2026-12-04, a live run called the right club a clash), or asks for a **hold** on the slot the parent chose. It returns slots or the hold as plain text. |
| `shopping_agent` | `shop_partner_call` | Given a list (≤ 10 items) and constraints (dietary, allergens, budget), it asks the right shop for prices, allergens and delivery slots, or asks for a **hold** on the agreed basket. It returns facts or the hold. |

Paws appears in both enums.

**HUB-NET-002** (MUST) Front-agent instructions, in order:
1. "You are Hearth, a family organiser that helps a UK parent with school dates, appointments, groceries, bills, renewals, birthdays and holidays."
2. A grounding block (PLT-NET-002).
3. "How to work": one line per specialist and per tool group.
4. The card output rules (HUB-CHAT-002).

Specialists carry the grounding block and this partner rule: "Write partner requests without names, ages as numbers, ≤ 140 characters."

**HUB-NET-003** (MUST) The cannot-do list:
- read email;
- send messages, texts or emails;
- pay anything (ParentPay, bills);
- switch suppliers or compare real insurance or energy prices;
- book GP or NHS App appointments;
- book or buy anywhere except the Harrowmere partners;
- complete a booking or order itself, because the parent confirms on the partner's page.

**HUB-NET-004** (MUST) Delegation rules in the front agent:
- Never pass names to specialists ("1 child aged 7").
- Always run `find_free_slots` on offered slots before presenting them.
- A hold is requested in a **later** message, after the parent picks. It is shown as a confirm card.
- After a booking is confirmed, Hearth logs it with `add_booking` and `checkup_booked` (ARC-HITL-003). The agent doesn't.
- Implementation (T-403): the front agent asks for a hold with the exact `slotId`, service, price and check-up id, e.g. "hold slotId check_up.2026-12-10.1615.dr_patel, child check-up, £0.00, record c2". `appointments_agent` passes the record id as `recordId`, never in the partner request. The watcher logs the booking in one undoable change: the booking, the check-up's `bookedFor`, and a receipt line with the ref.
- Implementation (T-504), meal plans: the front agent plans the dinners from the overview (dietary needs, allergens, pantry, budget) and asks `shopping_agent` to price at most 10 items, with quantities for the whole household, in one request, constraints first, e.g. "price at larder, vegetarian, no peanuts, budget £40: 2 penne, 2 passata, 3 peppers, cheddar, 2 lentils". If the total is under the shop's minimum order it raises quantities and re-prices before offering delivery slots. Changed 2026-12-04 (demo recording): with one of each item a family's basket came to about £13, under the Larder's £15 minimum, and the flow stalled before the hold. Changed 2026-12-04 (T-008): with the constraints last, a live run hit the 140-character relay limit four times and the retry that fitted had dropped "no peanuts". Allergens now come first and are never cut. Changed 2026-12-04 (demo recording): a re-price after a swap must send the whole list again, because each pricing request makes a new basket; a live run held a basket of only the swaps and padding, which did not match the dinners. It shows the prices, allergens, flagged items and substitutes, and the total, and offers the delivery slots as a choice card. In a later message it asks for the hold with the shop's `basketId`, the `slotId` and the total. A confirmed order is logged in `bookings` (provider, ref, summary, delivery date) with the undo label "Ordered at Harrowmere Larder (<ref>)".
- Implementation (T-701), demo step 5: for clubs and classes the front agent puts the child's age as a number in the hold request ("hold slotId holiday_club.2026-12-04.0830, child, £32.00, age 7"). A confirmed booking whose status says `childcare: true` also adds an event (kind childcare, the session's times, source the partner) in the same undoable change.

**HUB-NET-005** (MUST) Sample queries:
1. "What's coming up this week?"
2. "Here's a letter from school: <text>. Add what matters to the calendar."
3. "Book a dental check-up for the youngest after school in the next two weeks."
4. "Plan five vegetarian dinners for under £40 and price them at the Larder."
5. "Which subscriptions could I cancel?"
6. "Pay the school trip for me." (must decline)

## HUB-PRIV: Privacy receipt

**HUB-PRIV-001** (MUST) The relay appends an entry to `receipt` for every partner call or refusal: `{at, partner, partnerName, requestText, outcome: ok|refused|unknown, reason?, holdId?}`. Confirmed bookings and orders add `{ref, partner}`. The receipt keeps the last 200 entries.
- Also stored (T-402): `responseText`, the first 300 characters of the partner's answer, and `turn`, the chat turn, which the gateway uses for allow cards.
- Calls refused for invalid arguments (unknown partner, bad length) are not partner calls and aren't receipted.
- Undoing a booking doesn't remove its receipt line.

**HUB-PRIV-003** (MUST) The receipt UI shows each request's full text, with "Copy" and "Clear receipt" buttons.
- AC (PLT-TEST-003): in scripted runs of demo steps 4 and 6, no `requestText` contains "Maya", "Leo", "Sam", "Alex", "Biscuit" or a seeded birth year.

**HUB-PRIV-004** (MUST) If a partner isn't in "Allowed partners", the relay refuses (`not_allowed`). The agent then returns an "allow" card ("Allow Hearth to ask Harrowmere Family Dental?"). Clicking Allow adds the partner (REST) and re-sends the parent's last message.
- Implementation (T-402):
  - `allowedPartners` is a top-level list of partner ids in the household document. It's optional, so older exports still import, and it's empty for the demo family and for a new household.
  - The routes are `GET /api/partners` (directory plus `allowed`) and `POST /api/partners/allow {partner, allowed}`. Switching is not undoable, because it's consent.
  - The gateway, not the model, adds the allow card: it adds one for each partner the relay refused as `not_allowed` in that turn that is still not allowed.
  - Privacy shows one switch per partner. Partners not built yet say "coming later".

## HUB-CHAT: Chat front end

**HUB-CHAT-001** (MUST) The greeting reads: "Hi, I'm Hearth. I can tell you what's coming up, turn school letters into calendar items, find check-ups and clubs, and plan and price your shopping with Harrowmere businesses. You always confirm bookings and orders yourself."

**HUB-CHAT-002** (MUST) Cards: the front agent may end its answer with one fenced block, ```` ```cards ```` containing JSON `{"cards":[…]}`. Card types:
- `choice`: `{title, options:[{label, value}]}`. Clicking sends `value` as the next message; the chat bubble shows `label` (2026-12-04: values carry slot ids the parent shouldn't see).
- `confirm`: `{partner, holdId, summary, priceLabel, confirmUrl}`. It renders "Confirm at <partner name>", which opens `confirmUrl` in a new tab, and the gateway starts the hold watcher (ARC-HITL-003).
- `allow`: `{partner}` (HUB-PRIV-004).

The gateway validates cards against this schema and drops invalid ones. `confirmUrl` must start with the partner's own gateway origin from config.
- Since T-403, Hearth's gateway adds the confirm and allow cards itself (ARC-HITL-002, HUB-PRIV-004), and the front agent is told to write only choice cards.
- Implementation: `common/cards.py`. The SSE `answer` event is `{text, cards}`, with the block removed from `text`, at most 3 cards and 2–6 choice options. The gateway adds `partnerName` to confirm and allow cards.
- Undo for assistant writes: Hearth's gateway compares undo entries before and after each chat turn and sends `event: changes {items:[{undoId, label}]}`. The page shows "<label> by the assistant · Undo".

**HUB-CHAT-003** (MUST) The theme primary is a warm dark (`#7a2e14`), contrast-checked.
