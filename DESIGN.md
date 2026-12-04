# Hearth & the Harrowmere Neighbourhood (Design)

Working name: **Hearth**. Target: the Open Agentic Web hackathon (DevPost). UK market.
MVP scope: **one parent on one device**.

- Platform rules: `AGENTIC_WEB_GUIDE.md`
- Buildable requirements (the source of truth for development): `specs/`
- Original idea: `idea.txt`

> **Harrowmere** is a fictional English village (chosen 2026-12-04 to replace the real Essex village
> of Hullbridge; a web search found no real place of that name). Every business in this project is **fictional**.
> Every partner site must show a "Demo: fictional business" banner (spec `PLT-DEMO-*`), and
> business names must not copy any real business.

---

## 1. Concept

Hearth takes the **invisible mental load** off a busy UK parent. It remembers sizes, renewals,
check-ups, bills and school dates, and tells you what's due. It turns school letters into tasks,
audits subscriptions and drafts the awkward emails. It books and shops by asking **other agentic
websites** in the (fictional) Harrowmere neighbourhood, always with the parent's tap of approval.

Three promises (the pitch):

1. **Your family's data stays on your computer.** Hearth runs locally (`data/hearth.db`, ARC-PRIV-001), with no cloud server. Data goes only to the AI provider *you* choose.
2. **Nothing is booked, bought or sent without your tap.** Bookings and orders happen in the business's own window, where you type your details.
3. **You see exactly what left.** A privacy receipt lists every request sent to another site.

### Adjustments from the original idea

| Original | Adjusted | Reason |
| --- | --- | --- |
| Agents monitor 24/7 | **Briefing when the site opens** + `.ics` calendar reminders | The runtime lives only while the tab is open |
| Inbox Agent reads email | **Paste the letter into the chat** | No inbox access in a static site |
| Bank / comparison-site integration | **Pasted bank CSV**, parsed by local code; renewal radar with drafted emails | No bank or comparison-site agents exist |
| Real retailers and booking portals | **11 fictional Harrowmere partner sites**, built by us | Real sites have no agent networks and block browser calls (CORS) |
| Autonomous spending and messaging | **Draft, propose, one tap** | Irreversible actions require approval |
| About 12 chained agents | **4 agents in Hearth**; chains become site code | Cost, latency, runtime limits |
| Shared family memory | **One household on one computer**, with JSON export/import | Local only in the MVP (ARC-HOST-001) |
| "Recalled?" check | **Dropped** | It covers U.S. and Canadian recalls, not the UK |

---

## 2. The sites (12)

### 2.1 Hub

| Site | Role | Network |
| --- | --- | --- |
| **Hearth** | The family's organiser and the site that calls every partner | `hearth_family_hub` |

Hearth modules:

| Module | Covers | Needs AI? |
| --- | --- | --- |
| **Today** | Morning briefing, school bag and kit checklist, dinner ideas from the pantry, medicine schedules, chores and pocket money | Briefing: no; ideas: yes |
| **Calendar** | Timeline, clubs and clash detection, bin days, school terms, INSET days and holiday gaps, `.ics` export | No (the assistant adds items) |
| **Money** | Bank CSV import, weekly spend vs budget, subscription audit, bills calendar, renewal radar, meter readings | Analysis: no; drafts: yes |
| **Family records** | Members, sizes and the outgrown list, check-up intervals, pets, document expiry dates (month only), childcare scheme reconfirmations | No |
| **Occasions** | Birthdays, gift ideas, party RSVPs, Christmas planner, holiday itinerary and packing lists | Ideas: yes |
| **Assistant** | Chat, plus school-letter extraction and partner bookings and orders | Yes |
| **Privacy** | Privacy receipt, export/import, delete all | No |

### 2.2 Partner sites (11), all fictional businesses

| # | Site | Business | Hearth tasks it serves | Pattern | Tier |
| --- | --- | --- | --- | --- | --- |
| 1 | **Harrowmere Family Dental** | Dentist | 6-month check-ups | Booking (appointment) | **MVP** |
| 2 | **Harrowmere Larder** | Grocer | Weekly meal plan and grocery order | Shop | **MVP** |
| 3 | **Harrowmere Leisure** | Leisure centre | Swimming lessons, clubs, holiday clubs on INSET days and half term | Booking (session) | Tier 2 |
| 4 | **Harrowmere Outfitters** | Clothing, school uniform, gifts | Outgrown items, September uniform, birthday and Christmas gifts | Shop (variants) | Tier 2 |
| 5 | **Harrowmere Paws** | Pet boarding, grooming, pet shop | Boarding during holidays, grooming, pet food | Booking (stay + appointment) + Shop | Tier 2 |
| 6 | **Little Nest Childcare** | Childminder agency | Sick-day backup care, holiday gaps | Booking (session) | Tier 3 |
| 7 | **Harrowmere Motors** | Garage | MOT, servicing | Booking (appointment) | Tier 3 |
| 8 | **Harrowmere Home Services** | Boiler, gutters, chimney | Seasonal maintenance | Booking (appointment) | Tier 3 |
| 9 | **Harrowmere Eyecare** | Optician | Eye tests every 2 years | Booking (appointment) | Tier 3 |
| 10 | **Harrowmere Cuts** | Family hair salon | Haircuts | Booking (appointment) | Tier 3 |
| 11 | **Harrowmere Cottages** | Holiday cottages | Family holidays | Booking (stay) | Tier 3 |

Network names: `harrowmere_family_dental`, `harrowmere_larder`, `harrowmere_leisure`,
`harrowmere_outfitters`, `harrowmere_paws`, `little_nest_childcare`, `harrowmere_motors`,
`harrowmere_home_services`, `harrowmere_eyecare`, `harrowmere_cuts`, `harrowmere_cottages`.

### 2.3 Two templates, built once each

| Template | Used by | Shared with any site | Shared with Hearth only |
| --- | --- | --- | --- |
| **Booking** (slot kinds: `appointment`, `session` with capacity, `stay` with a date range) | Dental, Leisure, Paws, Little Nest, Motors, Home Services, Eyecare, Cuts, Cottages | business info, find slots | book (in the partner's window) |
| **Shop** (optional product variants such as size) | Larder, Outfitters, Paws | shop info, product search, delivery slots | place order (in the partner's window) |

Each partner = template + its own data file, theme, network file and config. After Dental and
Larder work, each further partner is mostly data, styling and tests.

---

## 3. Architecture

> **Updated 2026-11-28: the build runs on the Neuro SAN server.** Every agent network is served
> by neuro-san (Python): a `hearth` server on :8200 and a `harrowmere` partner server on :8300.
> Each site is a FastAPI gateway with a plain JS front end. Hearth reaches partners only through a
> `partner_call` relay tool, which enforces consent, a PII filter, limits and the receipt.
> Bookings and orders are **holds** that the parent completes on the partner's confirm page.
> Hosting is local first. The spec is `specs/05-architecture.md`, and it wins over the
> browser-runtime details below (the bridge, write window, BYOK and links.json are retired).

```text
 Browser ─▶ Hearth gateway :8080 ─▶ neuro-san hearth :8200 ──partner_call──▶ neuro-san harrowmere :8300
 Browser ─▶ Partner gateways :8101–8111 (pages, confirm, REST) ─────────────▶        (11 networks)
```

The original browser-runtime design, kept for reference:

```text
                    ┌──────────────────────────────────────────────┐
                    │ Hearth (hub)                                 │
  Parent ─────────▶ │  household record: IndexedDB, local only     │
                    │  plain JS: briefing, clashes, CSV audit,     │
                    │            renewals, free-slot finder, .ics  │
                    │  agents: hearth_assistant (front)            │
                    │           ├─ school_letter_reader            │
                    │           ├─ appointments_agent ─┐           │
                    │           └─ shopping_agent ─────┤           │
                    │  privacy receipt                 │           │
                    └──────────────────────────────────┼───────────┘
                     consent card before each partner │
       ┌─────────────────────────────┬────────────────┴───────────┐
       ▼                             ▼                            ▼
  Booking partners (9)          Shop partners (3)          (Paws is both)
  reads: info, slots → any site reads: info, products, delivery → any site
  write: book → Hearth only,    write: order → Hearth only,
         in the partner window         in the partner window
```

- **Why 4 agents:** the front agent's instructions are capped at about 5,000 characters, which
  can't hold 11 partner lines. Partners are grouped under two specialists with distinct workflows
  (booking vs shopping). The school-letter reader is a third workflow.
- **All model calls** use the parent's chosen router and key, partners included, since partner
  networks run in the parent's browser.
- **Partners get only short request text**, under 140 characters, with no names, birth dates,
  addresses or codes. Personal details are typed by the parent in the partner's own window.
- **Deterministic code replaces agent chains:** finding free slots, clash detection,
  recurring-payment detection, renewal dates and the briefing are plain functions that the
  agent calls as tools.

### Privacy (UK GDPR data minimisation)

- Store first names and birth year only. No NHS numbers, addresses, phone numbers or school names.
- Store document expiry as month and year, with no document numbers.
- Bank CSV: keep only date, description, amount and category. Raw files are not stored.
- The assistant reads summaries (ages, totals, recurring payments), never raw transactions.
- The UI states that the assistant sends what it reads to the chosen AI provider.

### Proactivity

1. The briefing is computed on every page load.
2. `.ics` export with alarms 7 days and 1 day before each date.
3. A "Brief me" button for an AI-written priority summary.
4. **Daily digest.** The `hearth_reminders` network runs on the neuro-san server's daily
   schedule (`periodic`, 06:30) and writes a digest that the briefing shows.

---

## 4. Demo script (about 3–4 minutes)

1. **Open Hearth.** The briefing is computed in Python, with no AI: dental overdue, car insurance renewing within a month, a Netflix price rise, and an INSET day with no childcare (the seed dates everything from today).
2. **The assistant is online.** The model key is in `.env`, read when `run_all.py` starts (keys typed into the page were retired with the browser runtime).
3. **Paste a school letter.** `demo_reset.py` prints one dated from today, with items the calendar doesn't have yet (a class assembly, library books, a nut-free bake sale). The items appear on the Timeline with undo.
4. **"Book Maya's dental check-up after school in the next two weeks."**
   1. A consent card appears, then the practice returns slots.
   2. The free-slot finder filters them, and a choice list appears.
   3. The parent picks one, the dental window opens and the parent confirms.
   4. A reference comes back and is logged.
5. **"Book a holiday club for Maya on the INSET day."** Leisure returns sessions, and booking opens in its window. *(Tier 2; the seed's INSET day moves with today's date, so the prompt names no weekday.)*
6. **"Plan 5 dinners: Maya's vegetarian with a peanut allergy, £40."** The Larder returns prices and allergens, and the order is placed in its window.
7. **"Which subscriptions should I cancel?"** The audit runs, and the assistant drafts a cancellation email.
8. **Privacy receipt** shows every request sent, with no names in them.
9. **Decline a card.** The assistant gives an honest answer.

## 5. Spec §6 conformance (summary)

> **Dropped** with the move to Neuro SAN server hosting (2026-11-28). An optional "web edition"
> export is T-903. The table is kept for reference.

| Check | Shown by |
| --- | --- |
| Two-agent network + manifest on HTTPS | `hearth_family_hub` (4 agents) |
| Default router + BYOK | Otari default; Connect with OpenRouter or Otari |
| Internal agent + grounded capability | Specialists + `website_*` actions |
| Exact peer network from a second origin after approval | Every partner call |
| The peer never gets the key or changes the router | Partner server logs (`--log`) |
| `sly_data` absent at the peer | No forwarding configured; logs |
| Visible errors (invalid network, cycle, budget, denied origin) | `scripts/conformance_demo` page |

## 6. Plan (phases)

| Phase | Scope | Exit |
| --- | --- | --- |
| 0 | Foundation: uv project, 2 neuro-san servers, gateway skeleton, `run_all.py` | Browser → gateway → neuro-san answers |
| 1 | Hearth core (SQLite, logic in Python, UI), no AI | Modules work with the servers stopped |
| 2 | Hearth agents (4 agents, coded tools, chat UI) | Letter flow + Q&A live |
| 3 | Booking engine + holds + confirm page + **Dental** | Dental smoke green |
| 4 | `partner_call` relay, receipt, hold → confirm → log | Demo step 4 |
| 5 | Shop engine + **Larder** + meal-plan flow | Demo step 6 |
| 6 | Daily digest (`periodic`) | Digest in the briefing |
| 7 | Tier 2: Leisure, Outfitters, Paws | Demo step 5 |
| 8 | No-PII run, a11y, READMEs, video | Demo 1–9 locally |
| 9 | Tier 3, Docker/HTTPS deploy, optional web edition | As time allows |

Detailed tasks are in `specs/90-tasks.md`.

## 7. Risks

| Risk | Mitigation |
| --- | --- |
| A cheap model calls tools unreliably | Test `alibaba/qwen3.8-flash` in Phase 2; document a fallback |
| Token cost (about 2,500 tokens per partner call) | One partner per message by design; concise instructions; spending-limited keys |
| 12 origins to host | Partners at subdomain roots; one config file drives all URLs |
| Child data leaks to a partner | Partner rules + tests + privacy receipt |
| A fictional business is confused with a real one | Demo banner on every page; distinct names |
| `write` actions run without a dialog | Hub writes are undoable with a visible Undo |
| No Neuro SAN step that waits for a person to approve | No irreversible tool; holds plus the partner confirm page |
| The LLM puts child data in a partner request | The `partner_call` PII filter refuses it; no-PII smoke run |
| 15 processes on one Windows machine | `run_all.py --tier mvp` starts 5; health-wait and clean stop |
| Server-paid model calls | Spending-limited key in `.env`; fallback model |
| No longer Open Agentic Web conformant | Accepted (2026-11-28); optional web edition later |

## 8. Open questions

1. ~~Deadline and team size~~: submission in the first week of January 2027; a team of one (decided 2026-12-04).
2. Hosting: Cloudflare Pages or Netlify? A domain for 12 subdomains?
3. ~~NHS facts~~: fully fictional, with "Demo prices" (decided 2026-12-04).
4. ~~Hosting~~: local first (decided 2026-11-28). Cloud deploy later (T-902).
