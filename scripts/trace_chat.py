"""Trace one chat turn on the Hearth network and show where the time goes (T-008).

Usage: uv run python scripts/trace_chat.py [--query N | --text "..."] [--label NAME]
       [--partners dental,larder,leisure] [--network NAME] [--timeout 300]

Start the stack first (scripts/run_all.py). The script sends the message straight to the
neuro-san server (default: the hearth network; --network traces a partner network the way
the relay calls it, with no sly_data) (MAXIMAL chat filter), as the gateway does, and stamps every streamed
message with the time it arrived. It writes:
  logs/trace-<label>.json   every message, with its arrival time and agent chain
  logs/trace-<label>.html   a timeline to review in a browser (open it from disk)
The partners in --partners are passed as allowed in sly_data for this turn only; Settings is
not changed. The turn does write to the local demo data (holds, timeline items):
run scripts/demo_reset.py afterwards for a clean demo.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
import time
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common.config import REPO_ROOT, load_config, server_url  # noqa: E402
from hearth.store import HOUSEHOLD_ID  # noqa: E402
from scripts.smoke import sample_queries  # noqa: E402

LOG_DIR = REPO_ROOT / "logs"
NETWORK = "hearth_family_hub"


def chain(message: dict) -> str:
    origin = message.get("origin") or []
    return " > ".join(o.get("tool", "?") for o in origin) or "?"


def run(text: str, partners: list[str], timeout: float, network: str = NETWORK) -> dict:
    config = load_config()
    if network == NETWORK:
        server = "hearth"
    else:
        server = next(s["server"] for s in config["sites"] if s["network"] == network)
    base = server_url(config, server)
    payload = {"user_message": {"text": text}, "chat_filter": {"chat_filter_type": "MAXIMAL"}}
    if network == NETWORK:
        payload["sly_data"] = {"household_id": HOUSEHOLD_ID, "allowed_partners": partners,
                               "turn_id": uuid.uuid4().hex}   # as the gateway: relay limits are per turn
    events = []
    started = time.monotonic()
    with httpx.Client(timeout=timeout) as http:
        with http.stream("POST", f"{base}/api/v1/{network}/streaming_chat", json=payload) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.strip():
                    continue
                message = (json.loads(line).get("response") or {})
                message.pop("chat_context", None)
                events.append({"t": round(time.monotonic() - started, 2), "type": message.get("type"),
                               "chain": chain(message), "text": message.get("text") or "",
                               "structure": message.get("structure")})
    return {"query": text, "seconds": round(time.monotonic() - started, 1), "events": events}


def summarise(trace: dict) -> list[dict]:
    """Gaps between messages, charged to the agent chain of the message that ended the gap."""
    rows, last = [], 0.0
    for event in trace["events"]:
        rows.append({"gap": round(event["t"] - last, 2), **event})
        last = event["t"]
    return rows


def render_html(trace: dict) -> str:
    rows = summarise(trace)
    total = trace["seconds"] or 1
    by_chain: dict[str, float] = {}
    for row in rows:
        by_chain[row["chain"]] = by_chain.get(row["chain"], 0) + row["gap"]
    top = sorted(by_chain.items(), key=lambda kv: -kv[1])
    out = ["<!DOCTYPE html><html lang='en'><meta charset='utf-8'><title>Trace</title><style>",
           "body{font:14px system-ui,sans-serif;margin:2rem;max-width:70rem}"
           "table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ddd;padding:4px 6px;"
           "vertical-align:top;text-align:left}.bar{background:#0b5d6b;height:10px}"
           "pre{white-space:pre-wrap;margin:0;max-height:12rem;overflow:auto;font-size:12px}"
           ".num{text-align:right;font-variant-numeric:tabular-nums}</style>",
           f"<h1>Chat trace: {trace['seconds']} s</h1><p><b>Query:</b> {html.escape(trace['query'])}</p>",
           "<h2>Time by agent chain</h2><table><tr><th>Chain</th><th class=num>Seconds</th><th>Share</th></tr>"]
    for name, secs in top:
        out.append(f"<tr><td>{html.escape(name)}</td><td class=num>{secs:.1f}</td>"
                   f"<td><div class=bar style='width:{100 * secs / total:.0f}%'></div></td></tr>")
    out.append("</table><h2>Timeline</h2><table><tr><th class=num>At (s)</th><th class=num>Gap</th>"
               "<th>Type</th><th>Chain</th><th>Text</th></tr>")
    for row in rows:
        body = row["text"] or (json.dumps(row["structure"], indent=1) if row["structure"] else "")
        out.append(f"<tr><td class=num>{row['t']:.1f}</td><td class=num>{row['gap']:.1f}</td>"
                   f"<td>{html.escape(str(row['type']))}</td><td>{html.escape(row['chain'])}</td>"
                   f"<td><pre>{html.escape(body[:3000])}</pre></td></tr>")
    out.append("</table></html>")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", type=int, help="index of a hearth sample query")
    parser.add_argument("--text")
    parser.add_argument("--label")
    parser.add_argument("--partners", default="dental,larder,leisure")
    parser.add_argument("--network", default=NETWORK)
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    if args.text:
        text = args.text
    else:
        queries = sample_queries({"server": "hearth", "network": NETWORK})
        if args.query is None:
            for i, q in enumerate(queries):
                print(f"{i}: {q}")
            return 0
        text = queries[args.query]
    trace = run(text, [p for p in args.partners.split(",") if p], args.timeout, args.network)
    label = args.label or (f"q{args.query}" if args.query is not None else "custom")
    LOG_DIR.mkdir(exist_ok=True)
    (LOG_DIR / f"trace-{label}.json").write_text(json.dumps(trace, indent=1), encoding="utf-8")
    (LOG_DIR / f"trace-{label}.html").write_text(render_html(trace), encoding="utf-8")
    print(f"{trace['seconds']} s, {len(trace['events'])} messages -> logs/trace-{label}.html")
    for name, secs in sorted(((r["chain"], r["gap"]) for r in summarise(trace)), key=lambda kv: -kv[1])[:8]:
        print(f"  {secs:6.1f}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
