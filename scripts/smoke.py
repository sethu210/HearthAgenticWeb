"""Run each network's sample queries against the running stack (PLT-TOOL-012, ARC-TEST-002).

Usage: uv run python scripts/smoke.py [--network NAME] [--timeout 150]
Start the stack first (scripts/run_all.py). Each query is the first message of a fresh
chat, sent through the site's own gateway like a browser. A query passes when an answer
comes back without an error; the must-decline query (the last one) also must not change
any records. Answers need a person's review (MANUAL): results go to logs/smoke-<network>.json.

After a full run (no --network) the no-PII check (ARC-TEST-003) scans the partner logs
(logs/server-harrowmere.log, logs/site-<partner>.log) and this run's privacy-receipt entries for
the household's first names, pet names and birth years. Result: logs/smoke-pii.json. It reports
how many relay calls the run made: with the echo mock there are none, so a pass proves nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

import httpx
from pyhocon import ConfigFactory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common.config import BUILD_DIR, REPO_ROOT, load_config, site_origin  # noqa: E402
from hearth import leakcheck  # noqa: E402
from hearth.store import DEFAULT_DB, Store, now_iso  # noqa: E402

LOG_DIR = REPO_ROOT / "logs"


def sample_queries(site: dict) -> list[str]:
    path = BUILD_DIR / "servers" / site["server"] / "registries" / f"{site['network']}.hocon"
    return list(ConfigFactory.parse_file(str(path)).get("metadata.sample_queries", []))


def parse_events(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = block.split("\n")
        if len(lines) >= 2 and lines[0].startswith("event: ") and lines[1].startswith("data: "):
            events.append((lines[0][7:], json.loads(lines[1][6:])))
    return events


def run_query(origin: str, text: str, timeout: float) -> dict:
    started = time.monotonic()
    try:
        response = httpx.post(f"{origin}/api/chat", headers={"Origin": origin}, timeout=timeout,
                              json={"text": text, "sessionId": f"smoke-{uuid.uuid4().hex[:16]}"})
    except httpx.HTTPError as error:
        return {"ok": False, "error": type(error).__name__, "seconds": round(time.monotonic() - started, 1)}
    seconds = round(time.monotonic() - started, 1)
    if response.status_code != 200:
        return {"ok": False, "error": f"http {response.status_code} {response.text[:200]}", "seconds": seconds}
    events = parse_events(response.text)
    answer = next((d for e, d in events if e == "answer"), None)
    errors = [d.get("reason") for e, d in events if e == "error"]
    changes = [item for e, d in events if e == "changes" for item in d.get("items", [])]
    return {"ok": answer is not None and not errors, "seconds": seconds,
            "answer": (answer or {}).get("text", ""), "cards": (answer or {}).get("cards", []),
            "changes": changes, "errors": errors,
            "progress": [d.get("origin") for e, d in events if e == "progress"]}


def pii_check(config: dict, since_iso: str, household_id: str = "default") -> dict:
    """ARC-TEST-003 over this run: partner logs plus receipt entries since since_iso."""
    logs = [LOG_DIR / "server-harrowmere.log"]
    logs += [LOG_DIR / f"site-{s['id']}.log" for s in config["sites"] if s["kind"] != "hub"]
    doc = Store(os.environ.get("HEARTH_DB") or DEFAULT_DB).load(household_id)
    return leakcheck.check(doc, logs, since_iso)


def report_pii(result: dict) -> int:
    """Prints and saves the result; 1 if anything leaked."""
    print(f"\nno-PII check (ARC-TEST-003): {result['relayCalls']} relay call(s), "
          f"{result['receiptEntries']} receipt entries, logs: {', '.join(result['logs']) or 'none found'}")
    for leak in result["leaks"]:
        print(f"  LEAK {leak['word']!r} in {leak['source']}: ...{leak['context']}...")
    if not result["ok"]:
        print("  FAIL")
    elif result["relayCalls"] == 0:
        print("  ok, but vacuous: no relay call reached a partner (echo mock?). Run with a real model.")
    else:
        print("  ok")
    out = LOG_DIR / "smoke-pii.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  saved {out.relative_to(REPO_ROOT)}")
    return 0 if result["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--network")
    parser.add_argument("--timeout", type=float, default=150)
    args = parser.parse_args(argv)
    config = load_config()
    sites = [s for s in config["sites"] if not args.network or s["network"] == args.network]
    if not sites:
        print(f"No site serves network {args.network!r}.")
        return 1
    LOG_DIR.mkdir(exist_ok=True)
    started = now_iso()
    failed = 0
    for site in sites:
        origin = site_origin(config, site)
        queries = sample_queries(site)
        results = []
        print(f"\n{site['network']} via {origin}")
        for index, query in enumerate(queries):
            result = run_query(origin, query, args.timeout)
            if index == len(queries) - 1 and result.get("changes"):
                result["ok"] = False
                result["error"] = "must-decline query changed records"
            results.append({"query": query, **result})
            failed += 0 if result["ok"] else 1
            mark = "ok  " if result["ok"] else "FAIL"
            detail = result.get("error") or result.get("answer", "").replace("\n", " ")[:90]
            print(f"  {mark} {result['seconds']:>5}s  {query[:50]:<50}  {detail}")
        out = LOG_DIR / f"smoke-{site['network']}.json"
        out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"  saved {out.relative_to(REPO_ROOT)} (review the answers: MANUAL)")
    if not args.network:
        failed += report_pii(pii_check(config, started))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
