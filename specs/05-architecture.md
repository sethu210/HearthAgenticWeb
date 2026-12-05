# 05 · Architecture on Neuro SAN (server-run)

Status: **ready** (decided 2026-11-28). It supersedes the browser-runtime parts of `00`, `10`, `20`
and `30` (listed in ARC-SUP) and replaces the former `50-neuro-san-service.md`.

Decision: all agent networks run on the **neuro-san** Python server. The sites are web front ends
served by a small gateway per site. Hosting is **local** first (ARC-HOST).

## ARC-STACK: Stack

**ARC-STACK-001** (MUST) The stack is:
- Python 3.12, managed with `uv`;
- `neuro-san` pinned (0.7.27 tested on Windows, 2026-11-28);
- FastAPI and uvicorn for the gateways;
- SQLite through the standard library `sqlite3`;
- `tzdata`, because Windows has no system time-zone database for `zoneinfo`;
- pytest;
- plain HTML, CSS and ES-module JS front ends, with no build step.

`neuro-san-studio` (nsflow) is optional, for visual debugging only.

**ARC-STACK-002** (MUST) There is one `pyproject.toml` with a committed `uv.lock`. Node is no longer required.

## ARC-TOP: Topology (local)

```text
 Browser ── http://127.0.0.1:8080 ──▶ Hearth gateway (FastAPI) ──▶ neuro-san "hearth" :8200
                                         │ static UI, REST, /api/chat      ├ hearth_family_hub
                                         │                                 └ hearth_reminders (periodic)
                                         │                                      │ partner_call (coded tool)
 Browser ── http://127.0.0.1:81xx ──▶ Partner gateway ×11 ──▶ neuro-san "harrowmere" :8300
            (confirm page, own forms)    │ static UI, REST, /api/chat      └ 11 partner networks
                                         └──────── shared partner SQLite (data/partners/<id>.db)
```

**ARC-TOP-001** (MUST) There are two neuro-san servers:
- **hearth** on `AGENT_HTTP_PORT=8200`, which serves only Hearth's networks;
- **harrowmere** on 8300, which serves the 11 partner networks.

Splitting them shows two organisations calling each other over HTTP. `config/sites.json` can map any partner to its own server later.

**ARC-TOP-002** (MUST) There is one gateway per site: Hearth on 8080 and partners on 8101–8111 (PTN-REG). The browser talks only to its site's gateway, on the same origin, so no CORS is needed. The neuro-san servers are never called from a browser.

**ARC-TOP-003** (MUST) Everything binds to 127.0.0.1. `scripts/run_all.py` starts both servers and all gateways for the tiers selected (`--tier mvp|tier2|all`). It waits until each is ready (servers: `GET /api/v1/list`; gateways: `GET /health`) and stops them all on Ctrl-C. If a process exits, it logs the time and exit code to `logs/<name>.log` and starts it again, up to 3 times per process; after that it stops everything. Processes run with Python's `faulthandler` on. Added 2026-12-04 (T-805): the Hearth gateway twice exited with code -1 and an empty log, and one exit took every site down; it could not be reproduced. `--self-test` sends "ping" through every gateway and exits 0 or 1.
- Verified 2026-11-28:
  - neuro-san 0.7.27 has no `/health` unless `AGENT_HEALTH_PROBE_PORT` is set, so `/api/v1/list` is used instead;
  - `AGENT_PORT` must be set as well as `AGENT_HTTP_PORT`, because it defaults to 8080, Hearth's port;
  - each server runs with `PYTHONPATH=build/servers/<server>;<repo>` and `AGENT_TOOL_PATH=coded_tools`, a module path;
  - placeholder ping networks stand in for site networks not built yet (`scripts/build.py` `REAL_NETWORKS`).

**ARC-TOP-004** (MUST) With no key in `.env` (or `MODEL=mock`), every network uses neuro-san's mock LLM (`neuro_san.test.llms.chat_mock_llm.ChatMockLlm`, which echoes), so the whole stack runs keyless for tests and demos of the plumbing.

## ARC-REPO: Layout (replaces PLT-REPO-001)

```text
agenticWeb/
  pyproject.toml  uv.lock  .env.example  config/sites.json
  hearth/                     # Python package
    logic/  store.py  seed.py  api.py (FastAPI routes)  gateway.py
    coded_tools/hearth_family_hub/  coded_tools/hearth_reminders/
    networks/hearth_family_hub.hocon  networks/hearth_reminders.hocon
    web/                      # static UI (HTML/CSS/JS)
  partners/
    booking/                  # site.py, engine.py, store.py, api.py, network.py, network.hocon.tmpl, coded_tools/, web/
    shop/                     # same shape
    sites/<id>/site.json  theme.css  overrides/   # data + content only
  servers/<server>/registries/manifest.hocon     # generated
  build/                      # generated HOCON + per-site coded-tool shims (gitignored)
  scripts/  build.py  run_all.py  smoke.py  new_partner.py
  tests/                      # pytest, named by requirement ID
  data/                       # SQLite files (gitignored)
```

**ARC-REPO-001** (MUST) `scripts/build.py` renders each partner's HOCON from its template and `site.json`. It writes the coded-tool shims, which bind a generic tool class to a site id, and both manifests into `build/` and `servers/`. Generated files are never edited by hand.

## ARC-NET: Networks

**ARC-NET-001** (MUST) Networks are Neuro SAN HOCON. Plain delegation with a `request` parameter is the default, and AAOSA is used only where an agent must pick among peers. Internal agents can't be called from outside their network.

**ARC-NET-002** (MUST) Each network's `llm_config`:

```hocon
{ "class": "openai", "model_name": ${MODEL}, "openai_api_base": ${OPENAI_API_BASE}, "use_responses_api": false }
```

This uses an OpenAI-compatible gateway (Otari or OpenRouter). The key is `OPENAI_API_KEY` from `.env`.
When `REASONING_EFFORT` is set in `.env`, the build adds `"reasoning_effort": ${REASONING_EFFORT}`. Added 2026-12-04 (T-008): with `none`, `qwen/qwen3.8-flash` stops spending 65–80% of its output tokens on hidden reasoning and still calls tools. VERIFY: the default model calls tools reliably (T-205).

Models come from OpenRouter only (decided 2026-12-04): `MODEL=qwen/qwen3.8-flash:nitro`. When `FALLBACK_MODEL` is set and differs from `MODEL`, the build writes `llm_config` as neuro-san's `{"fallbacks": [main, fallback]}`; the main entry gets `request_timeout: 30` and `max_retries: 1`, so a call that fails or stalls goes to the fallback model. Chosen fallback: `deepseek/deepseek-v4.1-flash` (2026-12-04 probe of five cheap tool-calling models: 5/5 correct `find_slots` calls, median 1.2 s; the dental and letter flows ran end to end; `openai/gpt-5-nano` was ruled out because it refuses `reasoning_effort: none`).

**ARC-NET-003** (MUST) Deterministic work (slots, totals, clashes, CSV audit, renewals) is in Python coded tools (`CodedTool.async_invoke(args, sly_data)`), not in agent chains. Each coded tool has unit tests that need no LLM.

**ARC-NET-004** (MUST) `sly_data` carries `household_id`, `allowed_partners` and `turn_id` (one per message, T-401). The gateway sets them, never the LLM. `allow.to_downstream` is empty for every external call, and no `sly_data` leaves a server.

## ARC-PARTNER: Hearth → partner calls

**ARC-PARTNER-001** (MUST) Hearth calls partners only through the **`partner_call` coded tool** (args: `partner` enum, `request` ≤ 140 characters). It calls `http://<server>/<network>` through neuro-san's HTTP client session. Direct external-agent tool references (`http://…/<network>`) are not used, because the relay enforces:
- **consent**: the partner must be in `allowed_partners`, set in Hearth Settings; otherwise it returns `{ok:false, reason:"not_allowed", partner}` and the UI shows "Allow Harrowmere Dental?";
- **PII filter**: refuse if the request contains a household first name, a pet name, a birth year, a postcode shape, an email address or a phone number;
- **limits**: 1 call per partner and 4 partner calls per message, with a 60 s timeout. A timeout is "unknown" and is never retried;
- **receipt**: every request and response summary is written to the privacy receipt.
- Implementation (T-401, 2026-11-29: `hearth/relay.py`):
  - The relay `POST`s `{"user_message": {"text": request}}` to the partner network's `streaming_chat` on its server. It sends no `sly_data` and no chat context.
  - The PII filter matches whole words for first names and pet names, the seeded birth years, a UK postcode shape, an email shape, and UK phone numbers (starting `0` or `+44`, 10–12 digits). The receipt stores refused text with the match replaced by `[removed]`.
  - Limits are counted per chat turn: the gateway sets a fresh `turn_id` in `sly_data` for every message. The `already_called` and `call_limit` refusals are receipted.
  - A connection failure is `partner_unreachable`, also outcome "unknown", and not retried either.
  - Holds: if the answer contains a 32-hex hold id, the relay checks it with the partner's `GET /api/holds/<id>`. Only a hold the partner reports as `held` is returned, and its summary and price come from the partner, not from model text. Each verified hold is recorded in Hearth's `hold_watches` table.

**ARC-PARTNER-002** (MUST) Partner networks expose read tools to any caller:
- `get_business_info`, `find_slots`, `get_shop_info`, `search_products` and `get_delivery_slots` (as in BKG-ACT and SHP-ACT, now coded tools);
- the reversible holds `hold_slot` and `hold_basket` (ARC-HITL).

Shops also expose `price_basket` (read; T-500). They expose no tool that completes a booking or order.

## ARC-HITL: Human confirmation (replaces the write window)

Neuro SAN has no documented step that waits for a person to approve a tool call (checked 2026-11-28). So no LLM-callable tool is ever irreversible.

**ARC-HITL-001** (MUST) `hold_slot` and `hold_basket` create a **hold**: the exact slot or lines and the price, a 10-minute expiry, and no personal data. They return `{ok, holdId, summary, priceLabel, confirmUrl}`. Holds block the slot and stock until they expire.

**ARC-HITL-002** (MUST) Hearth's chat shows a **confirm card** ("Confirm at Harrowmere Family Dental"). Hearth's gateway builds it from the holds its relay verified in that turn (T-403); a model-written confirm card is dropped when a real one exists. The card opens `confirmUrl` (the partner gateway, `/confirm?hold=…`) in a new tab. There the parent sees the details, types their name, email and so on, and clicks "Book" or "Don't book". Only the partner's REST endpoint, behind a human click, completes the booking.

**ARC-HITL-003** (MUST) Hearth's gateway polls `GET <partner>/api/holds/<holdId>` (server to server) until the status is `confirmed`, `declined` or `expired`, for at most 10 minutes. On `confirmed` it logs the booking to Hearth (ref, partner, date) with Undo. The partner returns no personal data in the status.
- Implementation (T-404, `hearth/watcher.py`):
  - Watching starts when the relay verifies a hold, not when the confirm card is clicked. That way a parent who books from a copied link is still seen.
  - It polls every 3 s. The limit is 12 minutes: the 10-minute hold plus time for the confirm click. After that an unreachable partner gives "unknown", and nothing is logged.
  - A 404 from the partner counts as expired.
  - A shop's status says `kind: "order"`; it is logged the same way, as "Ordered at <partner> (<ref>)" with the delivery date (T-504).
  - A booking is logged once per ref.
  - The page polls `GET /api/holds` while a hold is waiting and shows "Booked at <partner> (<ref>) · Undo".

**ARC-HITL-004** (MUST) Hearth's own writes (`add_timeline_items`, `update_record`) stay reversible, with Undo (HUB-OPS).

## ARC-CHAT: Chat API

**ARC-CHAT-001** (MUST) `POST /api/chat {text, sessionId}` on each gateway. The gateway:
- adds `sly_data`;
- forwards to `POST /api/v1/<network>/streaming_chat`;
- streams NDJSON back as server-sent events (progress lines and the final `AGENT_FRAMEWORK` answer);
- keeps `chat_context` per `sessionId` in memory.

**ARC-CHAT-002** (MUST) The answer may contain one JSON block (`{"cards":[…]}`) for choice lists and confirm cards. The UI renders it; plain text is otherwise shown as text.
- The gateway tidies the text (`common.cards.tidy_text`, 2026-12-04): it drops `**`/`__` emphasis markers, and when it sends a confirm card it drops any line that repeats a confirm link, since the card's button is the link. It turns Markdown table rows into plain lines ("| a | b |" becomes "a · b") and drops the `|---|` rows (added 2026-12-04, T-804: a priced basket showed its pipes in the demo video). When it sends an Allow card, it replaces every sentence about allowing with one fixed sentence: "Press Allow below to let Hearth ask <business>; it then carries on with this request by itself." (T-807: the model kept telling the parent to ask again after Allow, though Allow re-sends the message, and a prompt rule did not stop it.)

**ARC-CHAT-003** (MUST) Each site works with chat turned off or the server down: forms, lists and booking work.

## ARC-REM: Reminders (periodic)

**ARC-REM-001** (MUST) `hearth_reminders` runs daily at 06:30 through the manifest `periodic` entry (the front agent invoked as "event"). It calls `due_items` (deterministic) and writes a digest of at most 6 lines to SQLite. The briefing shows it. ~~VERIFY: the `periodic` key shape (T-251).~~ Verified in T-602 (2026-11-29), on neuro-san 0.7.27:
- The manifest value for `hearth_reminders.hocon` is a dict `{serve, public, periodic}`. `periodic` is one interaction `{enable, cron_schedule, second_at_beginning, text, sly_data, metadata}` (it may also be a bare cron string). `scripts/build.py` writes it: cron `30 6 * * *`, and `REMINDERS_CRON` overrides it (tests use every minute).
- The cron runs on the **server machine's local clock** (`datetime.now()`), so 06:30 means London time only on a UK-set machine. `due_items` itself always uses London's date.
- The front agent's function declares `"invocation": "event"`.
- The initiator posts `text` and puts `sly_data` inside `user_message`, where the server doesn't read it: the tools get no sly_data. Local Hearth has one household, so `due_items` alone falls back to it (`hearth.store.HOUSEHOLD_ID`). Every other Hearth tool still refuses with `no_household`.
- Implementation (T-601): `due_items` is the briefing's overdue and "soon" items (`hearth/logic/reminders.py`), so it has the same windows. The digest is those items as at most 6 lines, most urgent first; when there are more, the last line is "And N more on the Today page". With `save: true` it is saved. The digest is deterministic: the model only triggers it, and the text `call due_items {"save": true}` works for a real model and for the scripted mock. The last 30 digests are kept.

## ARC-PRIV: Privacy

**ARC-PRIV-001** (MUST) All household data is in `data/hearth.db`, local and gitignored. The minimisation rules of HUB-DATA still apply: first names and birth year only, no NHS numbers or addresses. Hearth has export, import and "Delete everything".

**ARC-PRIV-002** (MUST) The UI says that the conversation, plus what the agents read, goes to the AI provider set in `.env`.

**ARC-PRIV-003** (MUST) Partner holds and bookings live in the partner's database only. Hearth stores the ref, date and service, never what the parent typed on the partner page.

## ARC-TEST

**ARC-TEST-001** (MUST) pytest suites:
- logic and coded tools (no LLM);
- gateways (FastAPI TestClient);
- the relay (consent, PII filter, limits);
- holds (expiry, double hold, confirm and decline).

**ARC-TEST-004** (MUST) Keyless end-to-end tests use the scripted mock LLM (`common/testing/scripted_llm.py`, `MODEL=scripted`). It turns `call <tool> {json}` into a real tool call. `uv run pytest -m server` starts a real neuro-san server with it. These tests are opt-in, and the default run needs no server.

**ARC-TEST-002** (MUST) `scripts/smoke.py` runs each network's sample queries against running servers and records pass or fail per query (live, MANUAL review). `--network` limits it to one network.

**ARC-TEST-003** (MUST) A no-PII test: across every relay call in the smoke run, no seed first name, pet name or birth year appears in partner-server logs.
It is `hearth/leakcheck.py`, run by `scripts/smoke.py` after a full run (result in `logs/smoke-pii.json`) and by the live flow test. It also scans the run's privacy-receipt request text, matches whole words, and reports the number of relay calls: with zero (the echo mock) a pass is vacuous and says so. The live flow test (scripted mock, `pytest -m server`) requires at least one relay call.

## ARC-HOST

**ARC-HOST-001** (MUST) Hosting is local only for now (`run_all.py`).
**ARC-HOST-002** OPEN: a later Docker Compose deploy with HTTPS (`AGENT_SESSION_REQUIRE_HTTPS=true`).

## ARC-SUP: What this supersedes

| Old | Status | Replaced by |
| --- | --- | --- |
| PLT-REPO-001, PLT-TOOL-*, PLT-RT-*, PLT-SEC (CSP/bridge), PLT-HOST-* | ~~retired~~ | ARC-REPO, ARC-TOP, ARC-NET, ARC-HOST |
| PLT-LINK-*, HUB-LINK-*, links.json, manifests, consent cards from the runtime | ~~retired~~ | ARC-PARTNER |
| HUB-ACT-* (`website_*` actions), HUB-SITEJS-* | rewritten as coded tools / HUB-CHAT (done, T-003) | ARC-NET-003 |
| HUB-DATA storage (IndexedDB) | rewrite | SQLite (ARC-PRIV-001); the schema stays |
| HUB-LOGIC-* | port JS → Python | same IDs and ACs |
| BKG-ACT-*, SHP-ACT-* (bridge, write window) | rewrite | ARC-PARTNER-002, ARC-HITL |
| BKG-DATA, BKG-OPS, SHP-DATA, SHP-OPS, PTN-* | **kept** | (data moves from `site-data.js` to `site.json`) |
| PLT-DEMO, PLT-PRIV, PLT-A11Y, PLT-ACT-005 (dates, pence) | **kept** | |
| Open Agentic Web spec conformance (DESIGN §5) | **dropped** | Optional "web edition" later (T-901) |
