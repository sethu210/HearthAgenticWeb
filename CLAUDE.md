# Project: Hearth & the Hullbridge agentic websites

Open agentic websites conforming to the Worldwide Agentic Web MVP spec (cognizant-ai-labs/agentic-web),
built for the Open Agentic Web hackathon. UK market. All Hullbridge businesses are fictional.

## Read first
- `AGENTIC_WEB_GUIDE.md`: platform rules (spec, skill workflow, hosting). Follow its hard rules (§10).
- `DESIGN.md`: what we're building and why.
- `specs/`: **the source of truth for development** (spec-driven). Start with `specs/README.md`.

## Spec-driven workflow (mandatory)
1. Only implement requirements that exist in `specs/` and are not marked OPEN.
2. Write tests for a requirement's ACs before or with its code. Name tests and commits by requirement ID.
3. If behaviour must change, update the spec in the same change and say why.
4. Update task status in `specs/90-tasks.md` when a task is done.

## Neuro SAN (decided 2026-11-28)
All agent networks run on the neuro-san Python server (`specs/05-architecture.md`, which wins over
older spec text). Python 3.12 + uv; run `uv run ...`. Hosting is local only for now.
- Deterministic logic lives in Python coded tools with LLM-free tests.
- Hearth reaches partners only through the `partner_call` relay. No LLM-callable tool books or
  pays: partners create holds, and the parent completes them on the partner's confirm page.
- The browser talks only to its own site's gateway. neuro-san servers bind to 127.0.0.1.
- Keys live in `.env` (never committed).

## Upstream
The upstream repo is cloned at `C:\Users\Dell\Projects\agentic-web`. `SKILL_DIR` =
`C:\Users\Dell\Projects\agentic-web\skills\agentify-website` (runtime, templates, build/serve/check scripts).
Reference only since the move to Neuro SAN (the browser runtime is not used). Never edit it.

## Commands
- `uv run pytest -q`: all tests (no server, no key needed). `uv run pytest -m server`: live tests on a real neuro-san server with the scripted mock.
- `uv run python scripts/smoke.py [--network NAME]`: run sample queries against the running stack (review answers by hand).
- `uv run python scripts/build.py [--check]`: generate `build/servers/*` (networks, manifests, coded tools).
- Booking and shop partners: data and content in `partners/sites/<id>/site.json` + `theme.css`; the shared templates are `partners/booking/`, `partners/shop/` and `partners/combined/` (booking+shop, Paws) (shared page CSS and helpers in `common/web/partner.*`). Partner state lives in `data/partners/<id>.db` (`PARTNER_DATA_DIR` overrides; tests use a tmp dir).
- `uv run python scripts/run_all.py --tier mvp|tier2|all [--self-test] [--no-servers]`: start locally.
- Reminders: `hearth_reminders` writes the Today digest daily at 06:30 (server local time). To see it now, set `REMINDERS_CRON="* * * * *"` before `run_all.py` (it fires every minute).
- No key in `.env` means the mock LLM (echo) is used. `MODEL=scripted` uses the scripted mock, which can call tools.
