"""Start the neuro-san servers and site gateways locally (PLT-TOOL-011, ARC-TOP-003).

Usage: uv run python scripts/run_all.py [--tier mvp|tier2|all] [--no-servers] [--no-build]

Builds first, starts each needed neuro-san server (bound to 127.0.0.1 by
common.ns_server) and each gateway, waits until all are healthy, prints the URLs,
then stops everything on Ctrl-C or when any process exits. Logs: logs/<name>.log.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common.config import (REPO_ROOT, load_config, manifest_path, server_build_dir,  # noqa: E402
                           server_url, site_origin, sites_for_tier)
from common.env import llm_settings, use_mock  # noqa: E402

LOG_DIR = REPO_ROOT / "logs"
READY_TIMEOUT_S = 90
MAX_RESTARTS = 3      # per process; a gateway keeps no state in memory, so a restart is safe (T-805)


@dataclass
class Proc:
    name: str
    args: list[str]
    env: dict[str, str]
    ready_url: str
    popen: subprocess.Popen | None = field(default=None, repr=False)
    restarts: int = 0


def server_procs(config: dict, names: list[str], settings: dict[str, str]) -> list[Proc]:
    procs = []
    for name in names:
        port = str(config["servers"][name]["port"])
        env = {
            "PYTHONPATH": os.pathsep.join([str(server_build_dir(name)), str(REPO_ROOT)]),
            "AGENT_HTTP_PORT": port,
            "AGENT_PORT": port,           # fallback port; must not default to 8080 (Hearth)
            "AGENT_MANIFEST_FILE": str(manifest_path(name)),
            "AGENT_TOOL_PATH": "coded_tools",
            "AGENT_SERVER_NAME": name,
            "NS_BIND_HOST": config.get("host", "127.0.0.1"),
        }
        if not use_mock(settings):
            env["OPENAI_API_KEY"] = settings["OPENAI_API_KEY"]
        procs.append(Proc(f"server-{name}", [sys.executable, "-X", "faulthandler", "-m", "common.ns_server"], env,
                          f"{server_url(config, name)}/api/v1/list"))
    return procs


def gateway_procs(config: dict, sites: list[dict]) -> list[Proc]:
    procs = []
    host = config.get("host", "127.0.0.1")
    for site in sites:
        base = [sys.executable, "-X", "faulthandler", "-m", "uvicorn", "--host", host, "--port", str(site["port"]),
                "--log-level", "warning"]
        env = {"PYTHONPATH": str(REPO_ROOT)}
        if site["kind"] == "hub":
            args = base + ["--factory", "hearth.gateway:create_app"]
        else:
            args = base + ["--factory", "partners.gateway:create_app"]
            env["PARTNER_SITE_ID"] = site["id"]
        procs.append(Proc(f"site-{site['id']}", args, env, f"{site_origin(config, site)}/health"))
    return procs


def stamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def start(proc: Proc, append: bool = False) -> None:
    """Start a process; its output goes to logs/<name>.log (appended on a restart)."""
    LOG_DIR.mkdir(exist_ok=True)
    log = open(LOG_DIR / f"{proc.name}.log", "a" if append else "w", encoding="utf-8")
    log.write(f"--- {stamp()} {'restarted' if append else 'started'} by run_all.py\n")
    log.flush()
    env = {**os.environ, **proc.env}
    proc.popen = subprocess.Popen(proc.args, env=env, cwd=REPO_ROOT, stdout=log,
                                  stderr=subprocess.STDOUT)


def supervise(procs: list[Proc], restart=start, ready=None) -> str | None:
    """T-805: one check. A process that exited is logged with time and exit code and started
    again, up to MAX_RESTARTS times. Returns a message when run_all.py must stop, else None."""
    ready = ready or wait_ready
    for proc in procs:
        code = proc.popen.poll()
        if code is None:
            continue
        line = f"{stamp()} {proc.name} exited ({code})"
        with open(LOG_DIR / f"{proc.name}.log", "a", encoding="utf-8") as log:
            log.write(f"--- {line}\n")
        if proc.restarts >= MAX_RESTARTS:
            return f"{line}; restarted {proc.restarts} times already. Stopping. See logs/{proc.name}.log"
        proc.restarts += 1
        print(f"{line}. Restarting ({proc.restarts}/{MAX_RESTARTS}).", flush=True)
        restart(proc, append=True)
        if ready([proc]):
            return f"{proc.name} did not come back. Stopping. See logs/{proc.name}.log"
        print(f"{stamp()} {proc.name} is back.", flush=True)
    return None


def wait_ready(procs: list[Proc], timeout: float = READY_TIMEOUT_S) -> list[str]:
    """Return names of processes that did not become ready (or exited)."""
    pending = {p.name: p for p in procs}
    deadline = time.monotonic() + timeout
    while pending and time.monotonic() < deadline:
        for name, proc in list(pending.items()):
            if proc.popen.poll() is not None:
                continue
            try:
                if httpx.get(proc.ready_url, timeout=5).status_code == 200:
                    del pending[name]
            except httpx.HTTPError:
                pass
        if any(p.popen.poll() is not None for p in pending.values()):
            break
        time.sleep(0.5)
    return sorted(pending)


def stop(procs: list[Proc]) -> None:
    for proc in procs:
        if proc.popen and proc.popen.poll() is None:
            proc.popen.terminate()
    for proc in procs:
        if proc.popen:
            try:
                proc.popen.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.popen.kill()


def self_test(config: dict, sites: list[dict], servers_running: bool) -> list[str]:
    """Send 'ping' through each gateway like a browser. Returns failures."""
    failures = []
    for site in sites:
        origin = site_origin(config, site)
        try:
            page = httpx.get(origin + "/", timeout=5)
            if page.status_code != 200:
                failures.append(f"{site['id']}: page {page.status_code}")
            response = httpx.post(origin + "/api/chat", timeout=60,
                                  json={"text": "ping", "sessionId": f"selftest-{site['id']}"},
                                  headers={"Origin": origin})
        except httpx.HTTPError as error:
            failures.append(f"{site['id']}: {type(error).__name__}")
            continue
        if not servers_running:
            if response.status_code != 503:
                failures.append(f"{site['id']}: expected 503 offline, got {response.status_code}")
            continue
        if response.status_code != 200 or "event: answer" not in response.text:
            failures.append(f"{site['id']}: chat {response.status_code} {response.text[:120]!r}")
        else:
            print(f"  ok  {site['id']:<12} {response.text.split('data: ')[-1].strip()[:70]}")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tier", choices=["mvp", "tier2", "all"], default="mvp")
    parser.add_argument("--no-servers", action="store_true", help="gateways only (offline check)")
    parser.add_argument("--no-build", action="store_true")
    parser.add_argument("--self-test", action="store_true",
                        help="start, ping every site through its gateway, stop; exit 1 on failure")
    args = parser.parse_args(argv)

    if not args.no_build:
        from scripts import build
        if build.main([]) != 0:
            return 1

    config = load_config()
    settings = llm_settings()
    sites = sites_for_tier(config, args.tier)
    server_names = [] if args.no_servers else sorted({s["server"] for s in sites})
    procs = server_procs(config, server_names, settings) + gateway_procs(config, sites)

    print(f"Starting {len(procs)} processes ({'mock LLM' if use_mock(settings) else settings['MODEL']})...")
    for proc in procs:
        start(proc)
    try:
        failed = wait_ready(procs)
        if failed:
            print("Not ready: " + ", ".join(failed) + f". See {LOG_DIR}.")
            return 1
        print("\nReady:")
        for name in server_names:
            print(f"  neuro-san {name:<12} {server_url(config, name)}")
        for site in sites:
            print(f"  {site['name']:<26} {site_origin(config, site)}")
        if args.self_test:
            print("\nSelf-test:")
            failures = self_test(config, sites, servers_running=bool(server_names))
            for failure in failures:
                print(f"  FAIL {failure}")
            print("Self-test " + ("failed" if failures else "passed"))
            return 1 if failures else 0
        print("\nCtrl-C stops everything.")
        while True:
            problem = supervise(procs)
            if problem:
                print(problem)
                return 1
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping...")
        return 0
    finally:
        stop(procs)


if __name__ == "__main__":
    sys.exit(main())
