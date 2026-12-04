# Specs: how to use them (spec-driven development)

These specs are the **source of truth for building** Hearth and the Harrowmere partner sites.
`DESIGN.md` explains *why*; the specs say *what*, precisely enough to build and test against.

## Files

| File | Scope | ID prefix |
| --- | --- | --- |
| `05-architecture.md` | **Neuro SAN server architecture. It wins over any older rule; see ARC-SUP for what it retires** | `ARC-` |
| `00-platform.md` | Cross-cutting: config, privacy, demo safeguards, a11y, testing (browser-runtime parts retired by ARC-SUP) | `PLT-` |
| `10-hearth.md` | The hub: data, modules, logic, actions, agents, UI, privacy receipt | `HUB-` |
| `20-booking-template.md` | Shared booking-site template | `BKG-` |
| `30-shop-template.md` | Shared shop-site template | `SHP-` |
| `40-partner-sites.md` | Each partner's data, services, rules and config | `PTN-` |
| `90-tasks.md` | Ordered implementation tasks, each mapped to requirement IDs | `T-` |

## Conventions

- **Requirement IDs** are stable: `<PREFIX>-<AREA>-<NNN>`, e.g. `HUB-ACT-003`. Never reuse a retired ID; mark it `~~retired~~`.
- **Keywords**: MUST, MUST NOT, SHOULD, MAY (RFC 2119).
- **Acceptance criteria (AC)** are testable statements under a requirement. Each AC must map to at least one automated test or a named manual check (`MANUAL:`).
- **Status** per requirement: `draft` → `ready` → `done`. The status table is in `90-tasks.md`.
- **Open points** are marked `OPEN:`. Resolve them before the requirement is `ready`.
- **Verify points** are marked `VERIFY:`: platform behaviour to confirm against the runtime during implementation.

## Workflow

1. **Spec first.** Before writing code, the requirement exists and is `ready`.
2. **Tests next.** Write tests for its ACs (`uv run pytest`; manual checks listed in the PR).
3. **Implement** until the tests pass and `uv run python scripts/build.py --check` is clean.
4. **Trace.** Commit messages and test names cite requirement IDs, e.g. `HUB-LOGIC-004: clash detection`.
5. **Change = spec change.** If behaviour must change, edit the spec in the same commit, and say why.
6. **Done** = ACs pass, docs updated, status set to `done` in `90-tasks.md`.

## Glossary

| Term | Meaning |
| --- | --- |
| Hub | Hearth, the site that calls partners |
| Partner | A Harrowmere business site whose network Hearth calls |
| Coded tool | A Python `CodedTool` an agent calls: deterministic logic or data access |
| Relay | Hearth's `partner_call` tool: the only path to partners (consent, PII filter, receipt) |
| Hold | A reversible 10-minute reservation by a partner tool; no personal data |
| Confirm page | The partner's own page where the parent types details and completes a hold |
| Gateway | A site's FastAPI app: UI, REST, chat proxy to neuro-san |
| Pattern | Booking template or shop template |
| Pence | All money is stored as integer pence and displayed as `£12.50` |
