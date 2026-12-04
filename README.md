# Hearth and the Harrowmere agentic websites

Hearth is a family hub that takes the mental load off a busy UK parent: renewals, check-ups,
school dates, sizes, bills. It books and shops by asking other agentic websites in the
fictional neighbourhood of Harrowmere, and nothing is booked or bought without the parent's
click on the business's own page.

Built for the Open Agentic Web hackathon. All Harrowmere businesses and the demo family are
fictional. Every agent network runs on a [neuro-san](https://github.com/cognizant-ai-labs/neuro-san)
server.

- Why and what: `DESIGN.md`. The rules for building it (spec-driven): `specs/README.md`.
- Architecture, which wins over older spec text: `specs/05-architecture.md`.

## Run it

You need Python 3.12 and [uv](https://docs.astral.sh/uv/). It runs on Windows, macOS and Linux.

```sh
uv sync
uv run python scripts/run_all.py              # Hearth, Dental and Larder (the MVP tier)
uv run python scripts/run_all.py --tier all   # all 12 sites
```

`run_all.py` builds the generated files, starts both neuro-san servers and one gateway per site,
waits until each is ready and prints the addresses. Ctrl-C stops everything. Logs go to
`logs/<process>.log`.

Then open <http://127.0.0.1:8080>. On the first visit, choose **Load demo family** (Sam, Alex,
Maya, Leo and Biscuit the dog) or **Start empty**.

| Option | Effect |
| --- | --- |
| `--tier mvp\|tier2\|all` | Which sites to start (default `mvp`) |
| `--self-test` | Start, send "ping" through every gateway, stop. Exit code 0 or 1 |
| `--no-servers` | Gateways only: the pages, forms and booking work without any agent |
| `--no-build` | Skip `scripts/build.py` |

### The AI model

Copy `.env.example` to `.env` and set `OPENAI_API_KEY`, `OPENAI_API_BASE` and `MODEL`. Any
OpenAI-compatible Chat Completions endpoint works. `.env` is gitignored: never commit it.

With no key, every network uses neuro-san's mock model, which echoes the message back. The whole
stack still runs, which is enough to try the pages and the plumbing. `MODEL=scripted` uses a
scripted mock that can call tools (`call <tool> {json}`). The live tests use it.

### Tests and checks

| Command | What it does |
| --- | --- |
| `uv run pytest -q` | All offline tests: no server and no key needed. Stop `run_all.py` first, because one test expects the assistant to be down |
| `uv run pytest -m server` | Live tests on real neuro-san servers with the scripted mock, including Hearth booking at Dental and ordering at the Larder |
| `uv run python scripts/smoke.py [--network NAME]` | Sends each network's sample queries to the running stack. The answers are saved to `logs/smoke-<network>.json` for a person to review. A full run ends with the no-personal-data check |
| `uv run python scripts/build.py [--check]` | Generates `build/servers/*` (partner networks, manifests, coded-tool shims). `--check` validates only and writes nothing |

To see the daily reminder digest now, instead of at 06:30, set `REMINDERS_CRON="* * * * *"`
before `run_all.py`.

## Demo (DESIGN.md section 4)

The demo needs a model key in `.env` and the `tier2` sites (Leisure, for step 5).

```sh
uv run python scripts/demo_reset.py           # with run_all.py stopped: demo family, nothing allowed, no bookings
uv run python scripts/run_all.py --tier tier2
```

`demo_reset.py` moves old partner databases to `data/partners/old/` rather than deleting them.
Run it before each take.

| Step | Do | Expect |
| --- | --- | --- |
| 1 | Open <http://127.0.0.1:8080> | Briefing: dental overdue, car insurance, Netflix price rise, INSET day with no childcare |
| 2 | Point at "Assistant online" | The model from `.env` is in use |
| 3 | Assistant: paste the school letter that `demo_reset.py` prints (dated from today) | The assistant lists the assembly, library books and nut-free bake sale; after you agree they go on the calendar with an Undo toast |
| 4 | "Book Maya's dental check-up after school in the next two weeks." | Allow card → slots → choice → confirm card; book in the Dental tab; "Booked at …" toast |
| 5 | "Book a holiday club for Maya on the INSET day." | Leisure sessions → confirm in the Leisure tab |
| 6 | "Plan 5 dinners: Maya's vegetarian with a peanut allergy, £40." | Larder prices and allergens → order in the Larder tab |
| 7 | "Which subscriptions should I cancel?" | Audit and a drafted cancellation email |
| 8 | Privacy | Every request sent to a partner, with no names |
| 9 | Start a booking, then choose "Don't book" | Hearth says honestly that nothing was booked |

For the confirm pages, type fictional details (for example "Ann Example", `ann@mail.example`).

## Ports

Everything binds to 127.0.0.1. The browser talks only to a site's own gateway. The neuro-san
servers are never called from a browser.

| Port | What | Tier |
| --- | --- | --- |
| 8080 | **Hearth** (the hub) | mvp |
| 8101 | Harrowmere Family Dental (booking) | mvp |
| 8102 | Harrowmere Larder (shop) | mvp |
| 8103 | Harrowmere Leisure (booking: classes, holiday club) | tier2 |
| 8104 | Harrowmere Outfitters (shop: school uniform, gift wrap) | tier2 |
| 8105 | Harrowmere Paws (booking + shop) | tier2 |
| 8106–8111 | Little Nest Childcare, Motors, Home Services, Eyecare, Cuts, Cottages | tier3, placeholder `ping` networks for now |
| 8200 | neuro-san server **hearth**: Hearth's networks | |
| 8300 | neuro-san server **harrowmere**: all 11 partner networks | |

The sites, ports and tiers are in `config/sites.json`.

```text
 Browser ── :8080 ──▶ Hearth gateway ──▶ neuro-san "hearth" :8200
                        UI, REST, /api/chat      hearth_family_hub, hearth_reminders
                                                       │ partner_call relay (coded tool)
 Browser ── :81xx ──▶ Partner gateway ──▶ neuro-san "harrowmere" :8300
            confirm page, forms              11 partner networks
```

## Networks

Each network is a neuro-san HOCON file. Deterministic work (slots, totals, clashes, renewals,
the bank-statement audit) is done by Python coded tools that have LLM-free tests, not by the model.

**On the hearth server (8200)**

- `hearth_family_hub`: front agent `hearth_assistant`, with specialists `school_letter_reader`,
  `appointments_agent` and `shopping_agent`. Its tools are `get_household_overview`, `get_records`,
  `find_free_slots`, `add_timeline_items` and `update_record`, plus the relay tools
  `booking_partner_call` and `shop_partner_call`. Source: `hearth/networks/`.
- `hearth_reminders`: runs daily at 06:30 on the server's clock. Its `due_items` tool writes a
  digest of at most 6 lines, which Hearth's briefing shows.

**On the harrowmere server (8300)**

One network per partner, generated from a shared template and that partner's
`partners/sites/<id>/site.json`:

| Template | Partners | Tools |
| --- | --- | --- |
| `partners/booking/` | Dental, Leisure | `get_business_info`, `find_slots`, `hold_slot` |
| `partners/shop/` | Larder, Outfitters | `get_shop_info`, `search_products`, `get_delivery_slots`, `price_basket`, `hold_basket` |
| `partners/combined/` | Paws | Both sets |

No tool that an agent can call books, orders or pays. `hold_slot` and `hold_basket` only create
a **hold**: a 10-minute reservation with no personal data. The parent completes it on the
partner's own `/confirm` page, typing their details there. Hearth watches the hold and logs the
booking (with Undo) once it is confirmed.

Partner state lives in `data/partners/<id>.db` (`PARTNER_DATA_DIR` overrides).

## Privacy

- **Household data stays on this computer**, in `data/hearth.db` (gitignored). Hearth stores
  first names and birth years only: no addresses, NHS numbers, phone numbers or document numbers.
  Settings has export, import and "Delete all household data".
- **The AI provider** set in `.env` receives the conversation and what the agents read. The UI
  says so.
- **Partners are reached only through Hearth's `partner_call` relay** (`hearth/relay.py`), which
  enforces the following:
  - **Consent:** only partners the parent has switched on under Privacy → Allowed partners can
    be called. Otherwise the chat shows an "Allow Hearth to ask …?" card.
  - **Personal-data filter:** a request is refused if it contains a household first name, a
    pet name, a birth year, a postcode, an email address or a phone number.
  - **Minimal requests:** at most 140 characters, with no `sly_data` and no chat history.
    There is one call per partner and at most four per message. A timeout is reported as
    "unknown" and never retried.
- **The privacy receipt** (Hearth → Privacy) lists every request sent to a partner, and every
  refusal, with exactly the text that left.
- **Bookings and orders** live in the partner's database only. Hearth keeps the reference, the
  date and the service, never what the parent typed on the partner's page.
- **Tested:** `hearth/leakcheck.py` checks that no seed first name, pet name or birth year appears
  in the partner logs or the receipt. It runs in `pytest -m server` (with real relay calls) and at
  the end of a full `smoke.py` run.

## Layout

```text
common/      shared gateway, config, neuro-san launcher, scripted mock LLM, shared web assets
hearth/      the hub: logic/, store, REST api, gateway, relay, watcher, coded_tools/, networks/, web/
partners/    booking/, shop/, combined/ templates and sites/<id>/ (site.json + theme.css)
config/      sites.json
scripts/     build.py, run_all.py, smoke.py
specs/       requirements (the source of truth) and 90-tasks.md
tests/       pytest, named by requirement ID
build/ data/ logs/   generated, gitignored
```
