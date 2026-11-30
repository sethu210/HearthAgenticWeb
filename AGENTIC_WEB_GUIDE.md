# Open Agentic Web — Build Guide & Reference

Distilled from <https://github.com/cognizant-ai-labs/agentic-web>
(snapshot: commit `90d561d`, 2026-11-26; spec **MVP Profile 0.3**, 18 Nov 2026).
The upstream repo changes often. **Pull the latest before relying on any detail here.**

Key upstream sources:

| Topic | Upstream path |
| --- | --- |
| Spec (normative) | `docs/worldwide_agentic_web_mvp_spec.md` |
| Skill / workflow | `skills/agentify-website/SKILL.md` |
| Network design | `skills/agentify-website/references/network_design.md` |
| Site actions | `skills/agentify-website/references/site_actions.md` |
| Bundle & hosting | `skills/agentify-website/references/bundle_and_hosting.md` |
| Linking sites | `skills/agentify-website/references/linking.md` |
| No-source sites | `skills/agentify-website/references/live_url_mode.md` |
| LLM providers | `docs/providers/providers.md`, `docs/providers/otari.md` |
| Listed sites | `docs/agentic_websites.md` |
| HOCON reference | <https://github.com/cognizant-ai-lab/neuro-san/blob/main/docs/agent_hocon_reference.md> |

---

## 1. What an "open agentic website" is

A public website that publishes:

1. a public **`.json` agent network** (agents, instructions, tools): config, not code;
2. a **browser runtime** that runs that network in the visitor's browser (JavaScript);
3. a **chat UI** for the visitor to talk to the network;
4. a **settings UI** where the visitor picks LLM provider, model and key (BYOK).

### Key principles

- Networks are **declarative JSON** (serialized, fully resolved HOCON), not code.
- They **run in the browser**. No server-side agent runtime is required.
- **The visitor pays for LLM calls** with their own key, unless the site opts to pay through a proxy.
- Users choose which sites/agents they interact with.
- A network can **call another site's network by URL**, after visitor consent.
- Agents can call **MCP** tools. WebMCP is future work and is not supported by the skill runtime.
- Plain web infrastructure: HTML/CSS/JS/JSON, HTTPS, CORS, any static host.

### Three tenets (spec)

| Tenet | Requirement |
| --- | --- |
| 1. Common representation | Neuro SAN HOCON data model. Published as resolved, data-only JSON with no includes, no `${}` substitutions, no local paths or env vars. |
| 2. Browser execution & composition | JS runtime parses, validates, runs agents and tools, and loads peer networks into the *caller's* browser. |
| 3. Pluggable inference | Site default router/model, plus optional BYOK. The graph does not depend on the inference provider. |

---

## 2. Spec essentials (MVP Profile 0.3): the MUSTs

### Network content
- Stable network name, short description, front agent name.
- Each agent has a unique name, `function.description`, `instructions` (if it uses an LLM), and `tools`.
- Callable agents/tools expose JSON-Schema inputs.
- Model settings are **hints**. When a peer runs, the *caller's* router and model take precedence.
- **Private context (`sly_data`) is deny-by-default** across site boundaries. Fields allowed to cross must be named explicitly.
- External capabilities: peer network URLs, MCP descriptors (`{"url": ..., "tools": [...]}`), registered site actions.
- The runtime **must fail closed** and report unavailable capabilities. It must never bypass CORS or browser security.

### Runtime behavior
- Reject malformed networks, duplicate or missing refs, a bad front agent, or unsupported executables **before any model call**.
- Support streaming, tool calls, delegation, error propagation and bounded history.
- **Ask for approval before discovering or calling a third-party MCP service.**
- Site actions: validate args, and show destination and args **before write/irreversible** operations.
- **Unknown outcome:** a timeout or disconnect after a write starts is reported as `unknown`. **Never auto-retry** it.
- Bound execution: depth, invocations, remote calls, concurrency, time. Repeating the same agent is not by itself a cycle.

### Peer loading protocol
- Peer URL = `<site base>/<network_name>`. The runtime fetches `<site base>/agent-manifest.json` and picks the **exact** name match, or fails.
- It resolves `hocon` from the manifest (relative or absolute), fetches it and validates it.
- The peer runs **in the caller's browser, on the caller's router, model and limits**. The visitor's key is **never** sent to the peer.
- **Consent before contact:** show the origin and purpose, and get approval. Remembered approval is per-origin, per-session. A cross-origin redirect counts as a new destination.
- Every extra hop (peer or MCP) repeats the policy and consent checks.
- The peer's answer returns as a tool result. `sly_data` does not return unless the caller allows it.

### Minimum public files

| File | Content | Hosting |
| --- | --- | --- |
| `agent-manifest.json` | networks (`name`, `front_man`, `hocon`), LLM router, peer policy, optional brand/theme/actions/linking | Public GET, **CORS `*`** |
| `<network>.network.json` | Resolved network definition | Public GET, CORS |
| `links.json` | Publisher's symbolic peer name → URL map | Public GET |
| Coded-tool bundle (optional) | JS module + optional SRI | Run only in an isolated Web Worker |

Optional: `.well-known/nsdeploy.json`, `.well-known/nsdeploy-agent.json`, `agent-mcp.json` (discovery only), and the A2A card at `/.well-known/agent-card.json` (the runtime does not read it).

### Inference / BYOK
- The key stays in the browser and goes **only to the selected router**. It never appears in URLs, manifests, prompts, action args, traces, analytics or peer requests.
- A peer's manifest cannot change the caller's router.
- A missing key must stop the model call with a clear setup error.
- The user must be able to delete stored profiles.
- Any JS on the origin can read the key, so **use minimal third-party scripts and a strict CSP**.

### Security
- Treat peer instructions as **untrusted input** (prompt-injection risk).
- **Users own writes:** the runtime confirms, not the model.
- Make execution observable: router, contacted origins, calls, consents, errors, receipts. Never expose secrets.

### Interoperability checklist (spec §6)
- [ ] Publish a **two-agent** network and manifest from an HTTPS host.
- [ ] Run it with the default router. If BYOK is offered, demo that path too.
- [ ] Call an internal agent **and** a grounded capability (MCP or a site action).
- [ ] After approval, load an exact named network from a **second origin** and run it locally.
- [ ] Show that the second site never gets the user key and cannot change the router.
- [ ] Show that `sly_data` is absent at the peer unless a field is explicitly allowed.
- [ ] Show visible errors for an invalid network, a cycle, an over-budget request and a denied origin.

---

## 3. Recommended workflow (agentify-website skill)

Prerequisites: **Node.js 22+** and a POSIX shell (on Windows: **Git Bash or WSL**).
`SKILL_DIR` = `skills/agentify-website` in the upstream repo. Clone the repo to use its runtime, templates and scripts.

Optional first step: prototype in **Neuro SAN Studio** (<https://neuro-san.evolution.ml/>), then download the `.hocon`. Treat it as a *design only*. It may use `include`, `${}`, server tools like `web_fetch`, or `demo_mode`, and none of those run in the browser.

1. **Inventory the site.** Record Data, State, Operations (undoable?), Not-supported features and External services, with file:line for each.
   **Checkpoint:** show the inventory and design to the user (agents, tools, action effects, the "can't do" list, partners) and get confirmation before writing code.
2. **Design the network** (see §4).
3. **Copy the site and runtime** into a new folder (default `<site>_agentified`). Never modify the original site or `runtime/`.
   ```sh
   cp -R <site> <out>
   cp -R SKILL_DIR/runtime <out>/runtime
   ```
4. **Expose operations** as site actions (see §5) in `<out>/site-actions.js`.
5. **Write the network and manifest** from `templates/network.hocon`, `templates/agent-manifest.json` and `templates/links.json`. Replace every `<...>` and `TODO`. Use `nsdeploy` as `<protocol_name>`. Then build:
   ```sh
   node SKILL_DIR/scripts/build_network.mjs <out>/<network>.hocon --manifest <out>/agent-manifest.json
   ```
6. **Mount the assistant:** `templates/assistant-section.html` + `assistant.css` (set the `--ns-*` colors) + `templates/site.js` (GREETING, DIALOGS for each irreversible action). The page **must still work if the assistant fails to boot**. Remove any "no data leaves this page" claims.
7. **Test:**
   ```sh
   node SKILL_DIR/scripts/build_network.mjs <out>/<network>.hocon --manifest <out>/agent-manifest.json --check
   node --test "<out>/tests/*.test.mjs"        # quote the glob
   node SKILL_DIR/scripts/serve_site.mjs <out> --port 8080
   node SKILL_DIR/scripts/check_partner.mjs <partner-network-url> --origin <this-origin>
   node SKILL_DIR/scripts/check_partner.mjs <this-site-network-url>       # see what callers see
   ```
8. **Report:** output location and run command, hosting headers, network and actions, network URL, partners, what it can and cannot do, test results and known limits.

### Output layout
```text
<out>/
  index.html, styles.css, <page script as ES module exporting App.page>
  site.js                     boots assistant
  site-actions.js             registers actions
  <network>.hocon             SOURCE OF TRUTH
  <network>.network.json      generated, do not edit
  agent-manifest.json, links.json
  agent-mcp.json, .well-known/   generated, do not edit
  bridge/action-bridge.html, bridge/agent-manifest.json   generated, do not edit
  bridge/bridge-actions.js    optional: reads/writes shared with other sites
  bridge/write-window.js      optional: shared write UI
  runtime/                    copied unchanged
  tests/
```

### Live URL mode (no source access)
First ask whether the owner can publish files on that origin. If yes, get the source and use the normal mode.
If no, build a **companion assistant**: a separate static site.
- Crawl about 25 pages (owned or permitted sites only, respecting robots.txt) into `site-content.json` (`pages` + `records`, with no personal data).
- Use read actions `search_site_content` and `get_site_records` from `templates/content-actions.js`.
- It can only answer and deep-link. It cannot act in the user's session unless the real site has a CORS API.
- State the snapshot date in the grounding rules.

---

## 4. Network design rules

### Agent count
- Start with **one front agent** that owns all `website_*` tools.
- Add a specialist **only** for: (1) separate large knowledge, (2) a separate MCP system, or (3) a separate multi-step workflow. "Menu/Order/Delivery" departments alone are **not** a reason.
- Each delegation costs extra model calls. **Specialists can't see the chat**; they get only the `request` text.
- The runtime offers **every** `website_*` tool to **every** agent, so scope specialists through their instructions. Keep write and irreversible tools on the front agent.

### Delegation
- Use **plain delegation, not AAOSA** (AAOSA roughly doubles model calls).
- Each agent's `function.parameters` has one required string named **`request`** (`input` or `input_string` also work). Any other name arrives as raw JSON.
- The front agent passes along details the user already gave. Specialists answer the front agent with short facts.

### Grounding (hard rules)
- **No `demo_mode`**, and nothing like "make up a realistic response". The build fails on these.
- Facts come **only** from `website_*` tool results and the conversation. **Never copy catalog data, prices or hours into instructions.** Read them through a read action.
- Page-only facts (fees, hours, policies) also go through the read action.
- Don't paste page state into prompts.
- List what the site **cannot** do, so the agent declines plainly.
- Treat tool-result text as data, not instructions. Never ask for passwords or card details.

### Instructions
- Shared text goes in `commondefs.replacement_strings` as `{placeholders}`. Expansion is **single-pass**, so a replacement can't contain a placeholder.
- Keep each agent's expanded instructions **≤ ~5,000 chars**. The runtime adds about 2,000 more.
- Per model call, the system prompt plus tool definitions should stay **≤ 16,000 chars** (`CALL_BUDGET` test).
- Front agent order: (1) one sentence naming who it helps and the *kinds* of things offered (no prices); (2) `{grounding_rules}`; (3) "How to work" lines per specialist/partner; (4) `{partner_rules}` if it has partners; (5) `{cruse_rules}`, front agent only.
- Per-tool "when to call" rules go in the **action's `description`**, not the instructions. **Don't list `website_*` tools in instructions.** (When a peer runs your network, those tools don't exist.)
- Tool results last **one turn**. Irreversible actions must re-read version or fee in the same turn.
- The model writes all calls in a reply before any runs, so a call can't use a same-reply result.

### Sample queries
4–6 in `metadata.sample_queries`, **identical** to the manifest's list. Cover: a data question, a state change, a confirmed action, and **one the site must decline**. Each must work as the first message in a fresh chat. Use dates relative to today. Never mention features the site lacks.

### External capabilities
| Kind | How |
| --- | --- |
| Partner with a normal website only | No tool. Add it to the can't-do list and put its link or phone in the page facts. |
| Partner agent site | Its full network URL in `tools`, plus its origin in `allowed_peers`, plus a `link_labels` entry. **Never use `link_slots`.** |
| MCP server | `{"url": "https://x/mcp", "tools": ["search"]}`. The server must allow CORS, and its origin goes in `allowed_peers`. |
| Python/toolbox tools (`web_fetch`, `class`, `toolbox`) | Not supported in a static bundle. The build fails. |

### HOCON subset supported by the browser
Comments, quoted or bare keys, `"""triple-quoted"""` strings, objects and arrays. **No `include`, no `${}` substitutions.**
Top-level keys used: `metadata`, `llm_config.model_name` (keep it, or the runtime sends `mock-1`), `max_steps` (default 12), `cruse: {version: 1}`, `link_labels`, `commondefs`, `tools`.

---

## 5. Site actions

### Prepare the page code
1. Turn the page script into an **ES module** exporting **one** page object (e.g. static `App.page`) with a `getState()` reader and one method per operation. **The page's own buttons and forms call the same methods.**
2. **Refuse by returning** `{ok: false, reason, field}` and change nothing. A throw is reported as `unknown`.
3. Give each irreversible operation **one read-only check function** that it calls first. `site.js` reuses it for the dialog.
4. Add a **version counter** for state that irreversible actions depend on (e.g. a cart). Pass `expectedVersion` and refuse a mismatch. For amounts that can drift (e.g. date-based fees), pass `expectedFee`.
5. Import the page script by the **exact same URL** (no `?v=`), or you get duplicate state.
6. Return today's date (computed on each read) plus dates in both `2026-11-10` and `Tue, Nov 10, 2026` forms, and amounts as displayed (`$145.00`), with cents when needed.
7. Operations don't move focus or reset forms. They clear stale error messages for their panel.

### Registration (`actions.register(def)`)
| Field | Rule |
| --- | --- |
| `name` | Starts with a letter; `[A-Za-z0-9_-]`, ≤ 80 chars, unique. Exposed to the model as `website_<name>`. |
| `description` | What it does and returns, what it doesn't do, **when to call it** and what to read first. |
| `inputSchema` | Object schema. Allowed keywords: `type, properties, required, additionalProperties:false, items, enum, minimum, maximum, minLength, maxLength, minItems, maxItems, format(date\|email), title, description, default, x-*`. **No `pattern`.** Depth ≤ 8. |
| `effect` | `read` \| `write` \| `irreversible` |
| `availability` | Omit it (local-only) for page actions. Use `"bridge"` in `bridge-actions.js`. |
| `timeoutMs` | Default 180000. A timeout is reported as `unknown`. |
| `execute(args, ctx)` | Returns JSON (≤ 64 KB). Never returns `undefined`. |

Only names listed in `agent-manifest.json → actions.agentTools` become model tools.

Schema tips: use `enum` for IDs built from the real catalog; bound numbers and lengths; give every arg a short description; let the site's own function validate visitor-supplied values (email, counts).

### Choosing the effect
| Effect | Use | Dialog? |
| --- | --- | --- |
| `read` | Changes nothing (can take args, e.g. a price check) | No |
| `write` | Visible, **undoable** page change (cart, draft) | **No.** Runs immediately, which is a known gap against the spec |
| `irreversible` | Places, sends, books, pays, deletes, contacts | Yes, a confirmation dialog first |

**When unsure, use `irreversible`.** Writes should say "call only when the visitor asks".

### Receipts the model sees
- `{"status":"succeeded","result":...}`. Check `result.ok`.
- `{"status":"cancelled"}`: the visitor declined.
- `{"status":"unknown","error":...}`: it may have happened. **Do not retry.**
- `Error from tool '...': ...`: schema failure or site refusal; nothing ran.

### Never expose
Passwords, login, payment fields, file uploads, other people's records (unless the page's own check passes), fake server features, or cross-tab operations.

### Testing (copy `templates/tests/`)
Cover: every agentTool registered; reads leave the page unchanged; writes change state and refuse bad input; totals match hand-computed values at pricing boundaries; limits accepted exactly at the bounds (maxLength on every text field); irreversible actions hidden without a confirm callback; a decline changes nothing; an approved call stores the same record as the form; dialog details match; stale `expectedVersion` (older *and* newer) is refused; **no other person's data leaks** into any result, refusal or dialog.

---

## 6. Manifest (`agent-manifest.json`) essentials

```jsonc
{
  "brand": "<Site> Assistant",
  "networks": [{
    "name": "<network_name>",            // == .hocon filename, same everywhere
    "front_man": "<front_agent>",
    "hocon": "./<network_name>.network.json",
    "description": "One sentence shown at the top of the chat.",
    "sample_queries": ["...same as hocon metadata..."]
  }],
  "llm_router": {
    "base_url": "https://api.otari.ai/api/v1",
    "byok_router": "https://api.otari.ai/api/v1",
    "mock": false
    // "publisher_funded": true  -> base_url is the site's paid proxy; byok_router MUST differ
  },
  "allowed_peers": [],                    // partner + MCP origins (with port)
  "peer_policy": { "mode": "closed", "deny_origins": [], "note": "..." },
  "theme": { "primary": "#2563eb" },     // keep dark: white text sits on it
  "linking": { "protocol": "nsdeploy-link/v1", "exports": [...], "imports": [] },
  "agent_mcp": { "protocol": "nsdeploy-agent-mcp/v1", "available": false, ... },
  "deployment": { "mode": "static", ... },
  "actions": {
    "version": 1,
    "module": "./site-actions.js",
    "bridge": "./bridge/action-bridge.html",
    "agentTools": ["get_site_state", "add_item", "submit_order"]
  }
}
```

Network URL = folder holding `agent-manifest.json` + `/` + network name, e.g. `https://pizza.example/little_oven_pizza`.

---

## 7. Linking agent sites

### How a call works
- The visitor sees a **consent card** (partner label, host, first **140 chars** of the request). Nothing is fetched before they approve. "Always allow" lasts per host until reload. Same-origin calls get no card.
- After approval, the caller fetches the partner's manifest, network and `links.json`, and loads the partner's `bridge/action-bridge.html` in a hidden iframe.
- The partner's front agent receives **only the request text**: no chat history, no `sly_data`, no key.
- It runs on the **caller's router, key, model and step limit**.
- Limits per visitor message: **4 partner calls, 1 per partner, 24 agent calls, 90 s, nesting depth 5**. A partner that never answers hangs the chat until reload (no timeout).
- A partner gets **only the actions its own bridge shares**. Reads run in a hidden frame; writes open the partner's own window, where the visitor confirms and types personal details.
- Cost: a call uses more than the card's estimate (about 2,500 tokens observed).

### Let others call you (do this for every site)
1. Keep the generated `bridge/` files.
2. **Share reads** in `bridge/bridge-actions.js`: same name and input as the page action; `effect:"read"`, `availability:"bridge"`, `callerOrigins` (exact origins by default; `"*"` only if the read returns public-page facts and the owner agrees); listed in `agentTools`. The bridge frame has no page state, so use fresh stores or `fetch` + `DOMParser` (through `trustedHtml`). Nothing per-visitor or personal.
3. **Share writes** (optional) via `bridge/write-window.js`: exact `callerOrigins` (**never `"*"`**); args contain no names, emails, phones or addresses; check site rules first; show a form in the window with `confirmsInWindow: true`; return only a reference code.
4. Host with the correct headers (§8).
5. Use a small, widely available default model.

### Call a partner
1. Check it: `node SKILL_DIR/scripts/check_partner.mjs <partner-url> --origin <your-origin>`. If it errors, don't add it.
2. Declare it: exact URL in the agent's `tools`; origin in `allowed_peers` (`peer_policy.mode` stays `closed`); a `link_labels` entry in the hocon (`"<url>": "Partner Name"`). Tool name = URL path with `/` → `_`.
3. Add a "How to work" line saying what to ask, and keep `{partner_rules}`.
4. Requests: 1–2 sentences, **< 140 chars**, exact dates and counts, **no names, emails, phones or booking codes**.
5. Only promise visitors what the partner can actually answer (based on what its bridge shares).
6. Result prefixes: `The user declined…`, `Skipped …`, `Error from tool …` (`Failed to fetch` = down or no CORS), `Error from <host>…`; anything else is the answer. **Never render a partner's forms.**
7. If you send a CSP, allow partner origins in `connect-src` and `frame-src`.
8. Replace `localhost` partner URLs with https ones before going live, and rebuild.

### Local multi-site testing
Use **different host names** so the BYOK key cookie doesn't leak between sites:
```sh
node SKILL_DIR/scripts/serve_site.mjs siteA --port 8080 --open-as 127.0.0.1
node SKILL_DIR/scripts/serve_site.mjs siteB --port 8081 --open-as localhost
node SKILL_DIR/scripts/serve_site.mjs siteC --host ::1 --port 8083
```

---

## 8. Hosting

- Any static host. **HTTPS in production.** Load no third-party scripts.
- Send `Access-Control-Allow-Origin: *` on: `agent-manifest.json`, `<network>.network.json`, `links.json`, `agent-mcp.json`, `.well-known/nsdeploy.json`, `.well-known/nsdeploy-agent.json`. **Not** on business endpoints.
- Serve `runtime/sandbox-worker.js` with:
  `Content-Security-Policy: default-src 'none'; script-src blob:; connect-src 'none'; worker-src 'none'`
- **Don't** send `X-Frame-Options` or `frame-ancestors` for `bridge/`, because callers iframe it.
- Page CSP (recommended): allow the LLM router in `connect-src`, and partners in `connect-src` + `frame-src`. Trusted Types works with policy name `agentify-website`.
- Netlify `_headers` example:
  ```text
  /agent-manifest.json
    Access-Control-Allow-Origin: *
  /<network>.network.json
    Access-Control-Allow-Origin: *
  /links.json
    Access-Control-Allow-Origin: *
  /agent-mcp.json
    Access-Control-Allow-Origin: *
  /.well-known/nsdeploy.json
    Access-Control-Allow-Origin: *
  /.well-known/nsdeploy-agent.json
    Access-Control-Allow-Origin: *
  /runtime/sandbox-worker.js
    Content-Security-Policy: default-src 'none'; script-src blob:; connect-src 'none'; worker-src 'none'
  ```
- ES modules need HTTP, not `file://`. `python -m http.server` works for a single site but sends no CORS, so use `serve_site.mjs`.

### Publisher-funded inference (optional)
To pay for visitors' calls, set `llm_router.publisher_funded: true` with `base_url` pointing at your own proxy (e.g. a Cloudflare Worker) that:
- accepts OpenAI-format `POST /chat/completions` (streaming) **without** an Authorization header, and adds the site's key server-side;
- answers CORS preflight and sends ACAO on errors too;
- enforces a spending cap, per-visitor limits, allowed models only, its own `max_tokens` and a request size limit;
- returns `429` with a plain-text message when a limit is hit.

`byok_router` must differ from `base_url`.

---

## 9. LLM providers

The runtime uses the OpenAI Chat Completions API: `POST <router>/chat/completions` with `Authorization: Bearer <key>`, plus `GET /models` for the model check. **The provider must allow browser CORS.** Pick a model that **reliably makes tool calls**.

| Provider | Base URL | Example model | Notes |
| --- | --- | --- | --- |
| Otari (hosted, default) | `https://api.otari.ai/api/v1` (EU: `https://eu.api.otari.ai/api/v1`) | `alibaba/qwen3.8-flash` | Some models fail. Keys start `otk_`. "Connect with Otari" button. |
| OpenAI | `https://api.openai.com/v1` | `gpt-4.1-mini` | Works |
| OpenRouter | `https://openrouter.ai/api/v1` | `anthropic/claude-haiku-5.5` | Easiest way to use Claude from a browser. "Connect with OpenRouter" button. Free models are rate-limited. |
| Anthropic | `https://api.anthropic.com/v1` | `claude-haiku-4-5` | Needs the browser-access header (the runtime sends it) and an org that allows CORS. No model check. |
| LiteLLM (self-hosted) | `http://127.0.0.1:4000/v1` | your alias | Keys stay on the server |
| Ollama (local) | `http://127.0.0.1:11434/v1` | `gemma4:e4b` | Local testing only |

On loopback hosts, the runtime mirrors keys into a cookie readable by any local port, so use **low-limit keys**, then **Delete setup** and close the tab when done.

---

## 10. Hard rules checklist (do / don't)

- ❌ No `demo_mode`; no invented prices, times, IDs or statuses.
- ❌ Don't copy site data into instructions; don't paste page state into prompts.
- ❌ Don't hand-edit `runtime/`, `<network>.network.json`, `.well-known/*`, `agent-mcp.json` or the generated `bridge/` files. Edit the `.hocon` or manifest and rebuild.
- ❌ No keys, tokens or personal data in any published file. **The network file and its instructions are public.**
- ❌ Never put a visitor's name, email, phone or booking code in a partner request.
- ❌ Never share a write action with `"*"`. Never use `link_slots` for partners.
- ✅ Keep business rules in the site's own functions; actions only wrap them.
- ✅ If unsure whether an action is reversible, mark it `irreversible`.
- ✅ The original page stays usable without the assistant.
- ✅ The network name is identical in the `.hocon` filename, manifest and links.
- ✅ Run `build_network.mjs --check` and `node --test` before publishing, and fix every error (and warning, or justify it).

## 11. Known limitations (of the skill's patched runtime)

- Static hosting only; uses a patched copy of nsdeploy's runtime (based on commit `53a787c`).
- `write` actions run without showing the visitor first, which deviates from the spec.
- Every agent sees every `website_*` tool.
- Partner calls: at most 4 per message, 1 per partner; no timeout on a hung partner; the card shows only 140 chars.
- "Always allow" is per host until reload.
- The LLM provider must allow CORS.
- Tab-scoped: no background or scheduled work.
- WebMCP is not yet supported.

## 12. Ecosystem & community

- Hackathon: <https://cognizant-agenticweb.devpost.com/>; site: <https://worldwideagenticweb.org>
- Neuro SAN Studio (design/prototype): <https://neuro-san.evolution.ml/>
- nsdeploy (reference runtime): <https://github.com/cognizant-ai-lab/nsdeploy>
- Otari LLM gateway: <https://otari.ai> (hackathon credits; Discord `#otari-ai`)
- NANDA Index (agent registry): <https://nandaindex.org/>
- Get listed: open a PR adding a row to `docs/agentic_websites.md`. Useful peers and checkers there include Agent Atlas, Rayo (search), Agent Crash Test and RungLab Trust Peer.
- Examples to study: `examples/marrow_point_pizza[_agentified]`, `examples/guesthouse[_agentified]`, `examples/harbor_tours[_agentified]` (three sites that call each other).
- A compliance validation script was promised upstream before the challenge deadline. Check whether it has landed.
