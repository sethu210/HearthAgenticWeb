# 90 · Development plan (Neuro SAN, local hosting)

Architecture: `05-architecture.md`. Each phase starts by bringing its specs up to date with ARC
(the "S" task). Code follows the spec only after that.
Status: `todo` · `doing` · `done` · `blocked`.

## Milestones

| Milestone | Phases | Demo |
| --- | --- | --- |
| **M1 Walking skeleton** | 0 | Browser → Hearth gateway → neuro-san → answer, on Windows |
| **M2 Hearth alone** | 1–2 | Briefing, modules, letter reader, Q&A over household data |
| **M3 MVP** | 3–5 | Demo steps 1–4, 6–9 (Dental + Larder), all local |
| **M4 Proactive** | 6 | Daily digest from the periodic network |
| **M5 Full** | 7–9 | Tier 2 + polish + video; Tier 3 as time allows |

Progress (2026-12-04; deadline first week of January 2027): M1, M2 and M4 are done. M3 is done: demo
steps 1–4 and 6–9 run live on `qwen/qwen3.8-flash:nitro`, each recorded as a clip with Playwright
(`logs/recording/`, not in git). M5: Tier 2 is done and step 5 runs live; left are the final video
(T-804), T-808 (optional) and the MANUAL checks in T-106 and T-108. Tier 3 (T-901) is
optional.

## Phase 0: Foundation (M1)

| Task | Requirements | Done when | Status |
| --- | --- | --- | --- |
| T-000 Install Python 3.12 (uv) | ARC-STACK-001 | `python3.12` available | **done** (3.12.15, 2026-11-28) |
| T-001 `git init`, `.gitignore` (data/, build/, .venv/, .env, *.log) | PLT-REPO-003 | First commit | **done** (2026-11-29; first commit f323d71) |
| T-002 `pyproject.toml` + `uv.lock` (neuro-san 0.7.27, fastapi, uvicorn, httpx, pytest); `.env.example` (OPENAI_API_KEY, OPENAI_API_BASE, MODEL, FALLBACK_MODEL) | ARC-STACK-001/002, ARC-NET-002 | `uv sync` clean on Windows | **done** (2026-11-28) |
| T-003 **S:** revise 00/10/20/30 per ARC-SUP (retire IDs, coded-tool versions of actions, `site.json`) | ARC-SUP | Specs `ready`; no dangling IDs | **done** (2026-11-28) |
| T-004 `config/sites.json` (12 sites + 2 servers, ports, tiers) | PTN-REG-001, ARC-TOP-001/002 | Loader test passes | **done** (2026-11-28) |
| T-005 `servers/hearth` + `servers/harrowmere` manifests with a `ping` network each | ARC-TOP-001 | `/api/v1/list` shows `ping` on 8200 and 8300 | **done** (2026-11-28; placeholder ping network per site) |
| T-006 Gateway skeleton: static files, `/api/chat` streaming proxy, `/health` | ARC-CHAT-001, ARC-TOP-002 | TestClient tests; browser chat with `ping` | **done** (2026-11-28) |
| T-007 `scripts/run_all.py` (start/health-wait/stop, `--tier`) | ARC-TOP-003 | One command starts everything; Ctrl-C stops all | **done** (2026-11-28; `--self-test`) |
| T-008 Model check: `ping` answers via Otari default and the fallback | ARC-NET-002 VERIFY | MANUAL record of model + latency | **done** (2026-12-04: OpenRouter only. Main `qwen/qwen3.8-flash:nitro`; fallback `deepseek/deepseek-v4.1-flash` as neuro-san `fallbacks` (a main call that fails or takes over 30 s goes to it), chosen from five probed models; checked live with a broken main model: the letter answered in 6 s. 2026-12-01: OpenRouter, `qwen/qwen3.8-flash`. A direct tool-call probe answers in 2.2 s with a correct call; the Hearth network runs on it (T-205). Single-agent answers take 7–22 s, while partner and letter flows took 67–118 s. 2026-12-04: traced with `scripts/trace_chat.py`. Fixes: `REASONING_EFFORT=none` (hidden reasoning was 65–80% of output tokens); partners offer ≤ 10 slots from one `find_slots` call; shopping requests put allergens first. Now: letter 18 s, dental 37–45 s (was 123 s and timed out), meal plan 37–56 s. Per-call latency still spiked to 10–15 s at random (a meal-plan turn timed out at 120 s); `MODEL=qwen/qwen3.8-flash:nitro` (OpenRouter fastest-provider routing) had no call over 3 s in 12, and all 9 demo steps then ran live. Fallback set (see above) |
| T-009 Resolve OPENs: deadline/team, NHS facts, name check | PLT-DEMO-004, PTN-1 | Recorded in specs | **done** (2026-12-04): deadline first week of Jan 2027, team of one; NHS fully fictional; village renamed Hullbridge → Harrowmere (fictional) |

## Phase 1: Hearth core, no AI (M2)

| Task | Requirements | Done when | Status |
| --- | --- | --- | --- |
| T-101 SQLite store + HUB-DATA schema + export/import/delete | HUB-DATA-001..003, ARC-PRIV-001 | Round-trip test | **done** (2026-11-28) |
| T-102 Seed family relative to today | HUB-DATA-004 | Briefing has overdue + upcoming on any date | **done** (2026-11-28; tested on 6 dates incl. 29 Feb) |
| T-103 Dates (Europe/London, labels), money (pence) | PLT-ACT-005 | DST-boundary tests | **done** (2026-11-28) |
| T-104 Logic in Python: briefing, kit, clashes, free slots | HUB-LOGIC-001..004 | Boundary tests | **done** (2026-11-28) |
| T-105 Logic: CSV (3 UK bank layouts), categorise, recurring, weekly, renewals, meters, chores | HUB-LOGIC-005..009, 011, 012 | Unit tests | **done** (2026-11-28) |
| T-106 `.ics` export | HUB-LOGIC-010 | Imports into Google/Apple/Outlook (MANUAL) | doing: built and tested; MANUAL import into Google/Apple/Outlook pending |
| T-107 Hearth REST API + undo | HUB-OPS-001..003 | Undo deep-equal test | **done** (2026-11-28) |
| T-108 UI: Today, Calendar, Money, Family, Occasions, Privacy, Settings | HUB-UI-*, PLT-A11Y-001 | Works with the servers stopped; axe clean | doing: built; REST tested with servers stopped; browser + a11y pass done in T-802 (2026-11-30); the axe DevTools run itself is MANUAL |

## Phase 2: Hearth agents (M2)

| Task | Requirements | Done when | Status |
| --- | --- | --- | --- |
| T-200 **S:** HUB-NET/HUB-ACT as coded tools; card JSON format | ARC-NET-*, ARC-CHAT-002 | Spec `ready` | **done** (2026-11-28) |
| T-201 Coded tools: `get_household_overview`, `get_records`, `find_free_slots`, `add_timeline_items`, `update_record` | HUB-ACT (rev), ARC-NET-003/004 | Unit tests, no LLM | **done** (2026-11-28; relay tools are placeholders until T-401) |
| T-202 `hearth_family_hub.hocon`: `hearth_assistant` + `school_letter_reader`, `appointments_agent`, `shopping_agent` | HUB-NET (rev) | Loads on 8200; `/connectivity` correct | **done** (2026-11-28; `pytest -m server` checks it on a live server) |
| T-203 Chat UI: streaming, cards, Undo toast | ARC-CHAT-001..003 | Page works with chat off | **done** (2026-11-28; browser check 2026-11-30 in T-802: Allow card, confirm card, Undo toast) |
| T-204 Debug in nsflow (optional) | ARC-STACK-001 | Graph matches the spec | todo (optional) |
| T-205 Live: letter → timeline; overview Q&A; "Pay the school trip for me." declined | HUB-NET sample queries, ARC-TEST-002 | `smoke.py --network hearth_family_hub` green (MANUAL) | **done** (2026-12-04: the step 3 letter is now `seed.demo_letter`, with items not in the seed; recorded live: 3 items added with Undo. 2026-12-01: all 6 queries ok on `qwen/qwen3.8-flash`, reviewed: letter → items added, with a duplicate flagged; overview correct; payment declined with a reminder offered. The run found a seed bug (school events could land on the INSET day), fixed in HUB-DATA-004) |

## Phase 3: Booking engine + Dental (M3)

| Task | Requirements | Done when | Status |
| --- | --- | --- | --- |
| T-300 **S:** BKG as coded tools + holds + confirm page; `site.json` contract | ARC-PARTNER-002, ARC-HITL-001/002 | Spec `ready` | **done** (2026-11-29; slot ids, reason codes, Python validator, `.tmpl` template) |
| T-301 Booking engine: 3 slot kinds, seeded busy slots, refusals, SQLite per site | BKG-DATA-001..003, BKG-OPS-002/003 | Engine tests per refusal | **done** (2026-11-29; session and stay tested on synthetic sites) |
| T-302 Holds: create, expire, confirm, decline; status endpoint | ARC-HITL-001/003 | Expiry + double-hold tests | **done** (2026-11-29) |
| T-303 Partner gateway + page (services, hours, booking form, find booking) + `/confirm` page | BKG-PAGE-*, ARC-HITL-002, PLT-DEMO-001 | Works with the server down | **done** (2026-11-29; REST tested with no server; browser + a11y pass in T-802; axe DevTools run MANUAL) |
| T-304 Coded tools + `network.hocon.tmpl`; `scripts/build.py` renders per-site HOCON, shims, manifest | BKG-NET (rev), ARC-REPO-001 | Build idempotent; network loads on 8300 | **done** (2026-11-29; `pytest -m server` holds through the agent and confirms over REST) |
| T-305 Dental `site.json`, theme | PTN-1 | `smoke.py --network harrowmere_family_dental` green | **done** (2026-12-04; smoke green on the echo mock; live answers reviewed in the traces and step 4 and 9 recordings. Changed: one `find_slots` call, at most 10 slots) |

## Phase 4: Hearth ↔ partners (M3)

| Task | Requirements | Done when | Status |
| --- | --- | --- | --- |
| T-401 `partner_call` relay: consent allowlist, PII filter, limits, timeout = unknown | ARC-PARTNER-001 | Relay tests (each refusal) | **done** (2026-11-29) |
| T-402 Privacy receipt (relay log) + Settings "Allowed partners" | HUB-PRIV (rev), ARC-PARTNER-001 | No-names test | **done** (2026-11-29; switches in Privacy; scripted no-names run passes) |
| T-403 `appointments_agent` → Dental: slots → free-slot filter → choice card → `hold_slot` → confirm card | HUB-NET (rev) | Demo step 4 (MANUAL) | **done** (2026-12-04; demo step 4 recorded live twice, about 100 s: Allow → slots → choice → hold → confirm page → "Booked at …" with Undo. Chat fixes from the recording: ARC-CHAT-002 text tidy, choice label in the bubble) |
| T-404 Hold-status poller → booking logged in Hearth with Undo | ARC-HITL-003, ARC-PRIV-003 | Confirm, decline and expire paths tested | **done** (2026-11-29; toast checked in the browser 2026-11-30 with the scripted mock: "Booked at Harrowmere Family Dental (HFD-…) · Undo") |

## Phase 5: Shop engine + Larder (M3)

| Task | Requirements | Done when | Status |
| --- | --- | --- | --- |
| T-500 **S:** SHP as coded tools + `hold_basket` | ARC-PARTNER-002, ARC-HITL | Spec `ready` | **done** (2026-11-29; `basketId` so holds fit in 140 characters; `filteredOut`; reason codes) |
| T-501 Shop engine: catalogue, search, allergens, totals, slots, refusals | SHP-DATA-*, SHP-OPS-* | Totals boundary tests | **done** (2026-11-29) |
| T-502 Shop gateway + page + `/confirm` (address form) | SHP-PAGE-001, ARC-HITL-002 | Works with the server down | **done** (2026-11-29; REST tested with no server; browser + a11y pass in T-802; axe DevTools run MANUAL) |
| T-503 Larder `site.json` (60+ products, UK 14 allergens) | PTN-2, SHP-DATA-002/003 | Allergen consistency test | **done** (2026-11-29; 95 products) |
| T-504 `shopping_agent` meal-plan flow → `hold_basket` → confirm | HUB-NET (rev) | Demo step 6 (MANUAL) | **done** (2026-12-04; demo step 6 recorded live, about 105 s, order logged with Undo, after five takes. Fixes: allergens first in requests, whole list on re-price, household quantities to clear the £15 minimum, `deliverySlots` with a holdable quote (SHP-ACT-008)) |

## Phase 6: Reminders (M4)

| Task | Requirements | Done when | Status |
| --- | --- | --- | --- |
| T-601 `due_items` coded tool + tests | ARC-REM-001 | Boundary tests (7/30 days, 29 Feb, DST) | **done** (2026-11-29) |
| T-602 `hearth_reminders.hocon` + manifest `periodic` 06:30 | ARC-REM-001 VERIFY | Digest written on a forced run (MANUAL) | **done** (2026-11-29; VERIFY resolved; `pytest -m server` runs the real schedule every minute and sees the digest written, so no MANUAL step) |
| T-603 Briefing shows the latest digest | HUB-UI (rev) | Shown on open; hidden if none | **done** (2026-11-29; seen in the browser 2026-11-30: hidden before the first run, then "Morning digest" with `REMINDERS_CRON` every minute) |

## Phase 7: Tier 2 (M5)

| Task | Requirements | Done when | Status |
| --- | --- | --- | --- |
| T-701 Leisure (session kind; holiday club on INSET days) | PTN-3 | Smoke green; demo step 5 | **done** (2026-11-29; smoke green on the echo mock; demo step 5 keyless with the scripted mock in `pytest -m server`. 2026-12-04: recorded live, about 90 s, after two fixes: only built partners offered (PLT-ACT-004), and holiday clubs skip `find_free_slots`) |
| T-702 Outfitters (variants, gift wrap) | PTN-4 | Smoke green | **done** (2026-11-29; smoke green on the echo mock; browser pass in T-802) |
| T-703 Paws (booking + shop) | PTN-5 | Smoke green | **done** (2026-11-29; `partners/combined/`; smoke green on the echo mock; browser pass in T-802) |

## Phase 8: Polish + demo (M5)

| Task | Requirements | Done when | Status |
| --- | --- | --- | --- |
| T-801 No-PII run over the full smoke suite | ARC-TEST-003 | Passes | **done** (2026-11-30; `hearth/leakcheck.py` in `smoke.py` and the live flow test; `pytest -m server` passes with real relay calls; full smoke 12 networks green, no-PII ok but vacuous on the echo mock; a real-model smoke run is MANUAL) |
| T-802 A11y pass on all built sites | PLT-A11Y-* | Recorded | **done** (2026-11-30; see the record below; the axe DevTools run is MANUAL) |
| T-803 READMEs (run, ports, networks, privacy) | — | Written | **done** (2026-11-30; root `README.md`) |
| T-804 Demo script run end to end + video | DESIGN §4 | Recorded | doing: prep done 2026-11-30 (`scripts/demo_reset.py` + tests, runbook in README). 2026-12-04: every step (1–9) recorded live as a separate clip with Playwright and system Chrome (`logs/recording/record_*.py`); `demo_reset.py` prints the step 3 letter. 2026-12-05: T-805–T-809 done; one continuous run of steps 1–9 recorded (`logs/recording/record_full.py`, take 4: `logs/recording/full/hearth-demo.webm`, ~7 min 45 s). Fixes from the takes: undo toasts closed before typing, `recentHolds` in the overview (HUB-ACT-001), tables as plain chat text (ARC-CHAT-002). Left: the owner reviews the video and accepts it as final (MANUAL) |
| T-805 Hearth gateway exits (code -1, empty log) after a recording ends; `run_all.py` then stops every site | ARC-TOP-003 | Cause found and fixed, or reproduced and ruled harmless | **done** (2026-12-04): not reproduced in two clip-and-poll runs. A forced kill (`Stop-Process -Force`) gives exactly the same code, 4294967295, so the process was most likely ended from outside rather than crashing. Mitigated (ARC-TOP-003): `run_all.py` logs each exit with time and code and restarts the process, up to 3 times (checked live: back in about 2 s); `faulthandler` is on, so a real crash leaves a trace |
| T-806 Calendar shows "Sam: Sam: client visit" and "Alex: Alex: late shift" | HUB-DATA-004, HUB-UI | Seed titles without the name | **done** (2026-12-04; "Client visit", "Late shift"; a test checks no seeded title starts with its member's name) |
| T-807 "Press Allow, then ask me again": the model says it although Allow carries on by itself | HUB-PRIV-004, ARC-CHAT-002 | The gateway drops the sentence when it adds an Allow card, or the wording is fixed | **done** (2026-12-04; `tidy_text` replaces sentences about allowing with one fixed sentence when an Allow card is sent (ARC-CHAT-002); checked live on the holiday club and dental requests) |
| T-808 Privacy receipt shows a partner's raw answer (`**`, confirm links) | HUB-PRIV (rev) | Receipt text tidied like chat text (`tidy_text`) | todo (optional) |
| T-809 Free slots check the weekly availability, not the adults' diary events | HUB-LOGIC-004 | A child's slot needs at least one adult with no event or club then | **done** (2026-12-04, decided: yes. Reason `no_adult_free`; spec and test updated; live: Monday slots while both adults were out were dropped and the assistant said why) |

### T-802 record (2026-11-30)

Pages: Hearth (all 8 modules, chat, Allow and confirm cards, toasts), and Dental, Larder, Leisure,
Outfitters and Paws (home pages before and after a search, basket, and the `/confirm` pages for
bookings and orders). Tier-3 sites are placeholder `ping` networks with no pages yet. Chrome, keyboard
and an in-page checker (lang, title, one h1, heading order, duplicate ids, labels, control names,
repeated names, positive tabindex, rendered text contrast). axe could not run: the gateways' CSP
blocks loading it, and injecting it around the CSP was not done. MANUAL: run axe DevTools.

- Contrast: `tests/test_plt_a11y_contrast.py` checks every colour pair the CSS uses, per theme.
- Keyboard: skip link first; nav, forms, slot radios, cards, Allow and confirm reachable and usable
  by keyboard; visible `:focus-visible` ring (3px primary, white on dark headers and toasts).
- Errors: `role="alert"`, `aria-invalid` on the field, focus moved to it.
- Fixed (guarded by `tests/test_plt_a11y_static.py`):
  1. Repeated button names ("Add" ×95 at the Larder; "Edit", "Remove", "Save", "Mark done" in Hearth)
     now name their item, visible word first (WCAG 2.4.6, 2.5.3).
  2. Confirm pages: after Book or Don't book, focus went to an empty status element, and the form
     stayed visible because `.grid-form { display: grid }` beat `[hidden]`. Now the outcome takes
     focus, and a global `[hidden] { display: none !important }` rule hides the form.
  3. The Undo toast vanished after 10 s and was the only way to undo (WCAG 2.2.1). It now stays until
     dismissed (HUB-OPS-003 updated).
  4. Long unbroken text overflowed the chat log sideways (WCAG 1.4.10). Messages now wrap.

## Phase 9: Later

| Task | Requirements | Done when | Status |
| --- | --- | --- | --- |
| T-901 Tier 3 partners (Little Nest, Motors, Home Services, Eyecare, Cuts, Cottages) | PTN-6..11 | Smoke green each | todo |
| T-902 Docker Compose + HTTPS deploy | ARC-HOST-002 | OPEN | todo |
| T-903 Optional "web edition": export networks for the Open Agentic Web runtime | — | OPEN | todo |

## Definition of done (every task)

- Tests for the cited requirement ACs pass (`uv run pytest`); names cite requirement IDs.
- `uv run python scripts/build.py --check` is clean.
- The spec is updated if behaviour changed; the status here is set to `done`.
