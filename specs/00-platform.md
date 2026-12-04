# 00 · Platform (cross-cutting)

Status: **ready** (revised 2026-11-28 for the Neuro SAN server build, T-003).
Applies to all 12 sites. Architecture: `05-architecture.md`.

Retired IDs, which are never reused:
- ~~PLT-REPO-002~~, ~~PLT-CFG-003~~, ~~PLT-ORIG-002~~
- ~~PLT-TOOL-001..005~~ (the Node scripts)
- ~~PLT-RT-001..005~~
- ~~PLT-LINK-001..005~~ (replaced by ARC-PARTNER)
- ~~PLT-SEC-001..004~~ (browser-runtime headers)
- ~~PLT-HOST-001..004~~ (replaced by ARC-HOST)

## PLT-REPO: Repository

**PLT-REPO-001** (MUST) The layout is as in ARC-REPO. `build/`, `data/` and `logs/` are generated and never edited by hand.

**PLT-REPO-003** (MUST) No secrets, API keys or real personal data are committed. `.gitignore` covers:
- `.venv/`, `build/`, `data/`, `logs/`, `*.log`, `__pycache__/`;
- `.env` (`.env.example` is committed);
- `Idea.txt`, which is a personal planning note.

## PLT-CFG: Site configuration

**PLT-CFG-001** (MUST) `config/sites.json` is the single source for servers, sites, ports and networks:

```jsonc
{
  "servers": {
    "hearth":     { "port": 8200, "manifest": "servers/hearth/registries/manifest.hocon" },
    "harrowmere": { "port": 8300, "manifest": "servers/harrowmere/registries/manifest.hocon" }
  },
  "sites": [
    { "id": "hearth", "kind": "hub", "name": "Hearth", "tier": "mvp", "port": 8080,
      "server": "hearth", "network": "hearth_family_hub", "frontAgent": "hearth_assistant" },
    { "id": "dental", "kind": "booking", "name": "Harrowmere Family Dental", "tier": "mvp", "port": 8101,
      "server": "harrowmere", "network": "harrowmere_family_dental",
      "frontAgent": "harrowmere_dental_assistant", "refPrefix": "HFD", "phone": "01632 960101" }
    // … one entry per partner, exactly as PTN-REG
  ]
}
```

**PLT-CFG-002** (MUST) Ports, server URLs, partner lists in Hearth's `partner_call` enum and manifests are derived from `config/sites.json` by `scripts/build.py` or at gateway start-up. None are hand-typed elsewhere.
- AC: a loader test validates the file: unique ids, ports and networks; every `server` exists; `kind` ∈ `hub | booking | shop | booking+shop`; `tier` ∈ `mvp | tier2 | tier3`; it matches PTN-REG.

## PLT-ORIG: Local addresses and ports

**PLT-ORIG-001** (MUST) Everything runs on `127.0.0.1`:

| Process | Port |
| --- | --- |
| Hearth gateway | 8080 |
| Partner gateways 1–11 | 8101–8111 (order in PTN-REG) |
| neuro-san `hearth` | 8200 |
| neuro-san `harrowmere` | 8300 |
| nsflow (optional) | 4173 |

## PLT-TOOL: Scripts (Python, run with `uv run`)

| ID | Script | Behaviour |
| --- | --- | --- |
| **PLT-TOOL-010** | `scripts/build.py [--check]` | Validates config, renders partner HOCON and coded-tool shims into `build/`, and writes both server manifests. `--check` validates without writing and exits 1 on any problem. Idempotent. |
| **PLT-TOOL-011** | `scripts/run_all.py [--tier mvp\|tier2\|all] [--no-servers]` | ARC-TOP-003. Logs go to `logs/<process>.log`. |
| **PLT-TOOL-012** | `scripts/smoke.py [--network <name>]` | ARC-TEST-002. |
| **PLT-TOOL-013** | `scripts/new_partner.py <id> --kind booking\|shop` | Scaffolds `partners/sites/<id>/` with TODO-marked files and adds a config entry. |
| **PLT-TOOL-014** | `scripts/trace_chat.py [--query N \| --text ...] [--network <name>]` | T-008. Sends one message to a network on the running stack (hearth by default, with `sly_data` as the gateway sets it, `turn_id` included) and stamps each streamed message with its arrival time. Writes `logs/trace-<label>.json` and a timeline `logs/trace-<label>.html` with the time per agent chain. Read-only apart from what the turn itself does. |

## PLT-NET: Network conventions (all networks)

**PLT-NET-001** (MUST) Each LLM agent's `function.parameters` has exactly one required string, `request`. Coded-tool agents declare their own bounded JSON-schema parameters (PLT-ACT-004).
**PLT-NET-002** (MUST) Each front agent's instructions include a grounding block (answer only from tool results; say "I don't know" otherwise) and a site-specific "cannot do" list.
**PLT-NET-003** (MUST) `metadata.sample_queries` (4–6) include one query the site must decline, and each works as the first message of a fresh chat. `smoke.py` runs them.
**PLT-NET-004** (SHOULD) Each agent's instructions are ≤ 5,000 characters (cost and focus). A test checks this.
**PLT-NET-005** (MUST) The front agent's first sentence names the kinds of things the site offers, with no prices or times.
**PLT-NET-006** (MUST) Each network sets limits on iterations and execution time. `max_execution_seconds` is a top-level network key (confirmed in neuro-san's bundled examples, T-005). `max_iterations` is deprecated in neuro-san 0.7.27; the step limit is the top-level `max_steps` (checked in T-202). Hearth uses `max_steps: 40`. The default is 60 s for partners and 120 s for Hearth.

## PLT-ACT: Tool conventions (all coded tools)

**PLT-ACT-001** (MUST) Coded tools are thin wrappers over a domain function (engine or logic module). Gateway REST routes call the **same** functions, so the page and the agent always agree.
**PLT-ACT-002** (MUST) Refusals return `{ok:false, reason, field?}` and change nothing. Raise only on unexpected failure; the tool then returns `{ok:false, reason:"internal_error"}` and logs it.
**PLT-ACT-003** (MUST) Effects:
- `read` changes nothing;
- `write` is reversible (Hearth Undo, or a partner hold that expires);
- an `irreversible` effect (booking, ordering, paying, sending, deleting) is **never** an LLM-callable tool (ARC-HITL).

**PLT-ACT-004** (MUST) IDs in parameter schemas are `enum`s built from real data at build time. Strings and numbers are bounded. Formats such as dates and times are checked in code, and the expected format is stated in the description.
- Hearth's partner enums and business lists hold only partners that are built (`partners/sites/<id>/site.json` exists), each with its tagline. Added 2026-12-04 (T-008): asked for a holiday club, the model picked the unbuilt Little Nest Childcare, listed by name only, over Harrowmere Leisure.
**PLT-ACT-005** (MUST) Dates are returned as ISO (`2026-12-04`) **and** a label (`Fri 4 Dec 2026`). Times are `HH:MM`, 24-hour, Europe/London. Money is returned as pence (`priceP`) **and** a label (`£12.50`). Today is computed on every call.
**PLT-ACT-006** (MUST) Holds take `expectedPriceP` or `expectedTotalP`. A mismatch is refused.

## PLT-DEMO: Fictional-business safeguards

**PLT-DEMO-001** (MUST) Every partner page shows a persistent banner: "Demo site: <name> is a fictional business made for a hackathon demo. Nothing is booked, sold or delivered."
**PLT-DEMO-002** (MUST) Partner data uses:
- invented people;
- no real street addresses;
- phone numbers in the Ofcom drama range (`01632 960000`–`01632 960999`);
- `example.com`-style emails.

**PLT-DEMO-003** (MUST) There are no real payments, and checkout collects no card details.
**PLT-DEMO-004** (SHOULD) Before naming a business, confirm by search that no real Harrowmere business uses the same name. Resolved 2026-12-04 (T-009): the village is the fictional Harrowmere, so no real business shares these names.

## PLT-PRIV: Privacy

**PLT-PRIV-001** (MUST) No site sends analytics or loads third-party scripts or fonts. Everything is served by its gateway.
**PLT-PRIV-002** (MUST) Every site with chat states next to it: "Your messages, and the site data the assistant reads, are sent to the AI provider this site uses (<provider host>)." The host comes from `OPENAI_API_BASE`.
**PLT-PRIV-003** (MUST) Personal data typed on a partner confirm page stays in that partner's database. It is never returned to any agent or to Hearth (ARC-PRIV-003).
**PLT-PRIV-004** (MUST) Logs never contain API keys, `Authorization` headers or form field values (names, emails, phones, addresses). They may contain chat text.

## PLT-SEC: Gateway security

**PLT-SEC-010** (MUST) Gateways and servers bind to `127.0.0.1` only. Gateways send no CORS headers.
- Verified 2026-11-28: neuro-san 0.7.27 binds all interfaces and has no host setting. Servers are therefore started through `common/ns_server.py`, which sets the bind address to `NS_BIND_HOST` (default `127.0.0.1`) and then runs neuro-san's own entry point. neuro-san itself is unchanged. `netstat` shows `127.0.0.1:8200 LISTENING`.
**PLT-SEC-011** (MUST) Response headers on every page: `Content-Security-Policy: default-src 'self'; img-src 'self' data:; frame-ancestors 'none'`, plus `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`.
**PLT-SEC-012** (MUST) Limits:
- chat text ≤ 4,000 characters (pasted school letters fit);
- JSON request bodies ≤ 64 KB, except CSV import, which allows ≤ 1 MB;
- one chat in flight per `sessionId`; a second one gets 429.

**PLT-SEC-013** (MUST) State-changing REST routes accept only `POST` with `Content-Type: application/json`, and check that the `Origin` header equals the gateway's own origin. This is the CSRF guard.

## PLT-A11Y: Accessibility

**PLT-A11Y-001** (MUST) The UI is keyboard-operable throughout, with visible focus and labelled form fields. Colour contrast is ≥ 4.5:1, including white text on the theme primary.
**PLT-A11Y-002** (SHOULD) Every page passes an automated a11y check (axe in DevTools) with no serious issues. MANUAL: record the result in the task.

## PLT-TEST: Testing

**PLT-TEST-001** (MUST) `uv run pytest` runs all automated tests. Test files and test names cite requirement IDs (e.g. `test_hub_logic_004_slot_on_edge`).
**PLT-TEST-002** (MUST) Pure logic (briefing, clashes, CSV, recurring, slots, pricing, totals, holds) has boundary unit tests that need no LLM and no running server.
**PLT-TEST-003** (MUST) Personal-data leak tests: ARC-TEST-003 and HUB-PRIV-003.
**PLT-TEST-004** (MUST) Manual live checks per milestone: the demo steps in `DESIGN.md` §4, refusing a partner the parent hasn't allowed, declining a hold on the confirm page, and letting a hold expire. Record them in `90-tasks.md`.
