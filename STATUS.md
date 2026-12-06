# Status (2026-12-06)

A short handoff. The full task list is `specs/90-tasks.md`, which wins if the two disagree.
Deadline: first week of January 2027.

## Where things stand
- Milestones M1–M4 are done. In M5, Tier 2 is done and all nine demo steps (DESIGN §4) run live
  on OpenRouter (`qwen/qwen3.8-flash:nitro`, fallback `deepseek/deepseek-v4.1-flash`).
- `uv run pytest -q`: 583 passed (2026-12-05).
- Latest commits: `ca2073c` (T-804 row), `a4d9e72` (`recentHolds` in the overview; tables as
  plain chat text), `5128e34` (T-809, T-008), `34400f9` (T-805, T-806, T-807).

## T-804: the demo video
- One continuous run of steps 1–9, recorded by `logs/recording/record_full.py`
  (gitignored, like all of `logs/`).
- Take 4: `logs/recording/full/hearth-demo.webm`, about 7 min 45 s, with `transcript.txt`.
  Every step works. In step 8 the recorder stopped early (it couldn't print a ✅ to the
  Windows console), so the privacy page isn't scrolled. The recorder is fixed now.
- Earlier takes: `logs/recording/full-take1`, `full-take2`, `full-take3`.
- **Next:** watch take 4 and accept it, or record take 5 for a full step 8.
  Take 5 steps: stop the stack, run `uv run python scripts/demo_reset.py`, start the stack with
  `uv run python scripts/run_all.py --tier tier2`, then run
  `uv run python logs/recording/record_full.py`.
  Free memory first: Claude Code stopped the stack twice for low memory.

## Still open
- T-804: your review of the final video (MANUAL).
- T-106: import the `.ics` export into Google, Apple and Outlook (MANUAL).
- T-108: the MANUAL accessibility check that is left.
- T-808 (optional): tidy partner answers on the privacy receipt the same way as chat text.
- T-901 (optional): Tier 3 partners.
