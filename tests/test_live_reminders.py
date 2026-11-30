"""T-602, ARC-REM-001 VERIFY: neuro-san's periodic event initiator really runs hearth_reminders.

Opt-in: uv run pytest -m server
Builds with REMINDERS_CRON="* * * * *" (every minute) and the scripted mock, starts the hearth
neuro-san server (8200), and waits up to ~2 minutes for the digest to appear in Hearth's
database. Nobody calls the network: the server fires it from the manifest entry.
"""

import os
import socket
import subprocess
import sys
import time

import httpx
import pytest

from common.config import REPO_ROOT, load_config, server_url
from hearth import ops
from hearth.store import Store
from scripts import build

pytestmark = pytest.mark.server
SCRIPTED = {"MODEL": "scripted", "OPENAI_API_KEY": "", "OPENAI_API_BASE": "", "FALLBACK_MODEL": ""}


def test_t602_periodic_run_writes_the_digest(tmp_path, monkeypatch):
    config = load_config()
    port = config["servers"]["hearth"]["port"]
    for _ in range(20):                       # a previous live module's server may still be stopping
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                break
        time.sleep(1)
    else:
        pytest.skip(f"port {port} is in use; stop run_all.py first")
    monkeypatch.setenv("REMINDERS_CRON", "* * * * *")
    assert build.build(tmp_path, SCRIPTED) == []
    db = tmp_path / "hearth.db"
    store = Store(db)
    ops.load_demo(store, "default")
    assert store.latest_digest("default") is None
    server_dir = tmp_path / "servers" / "hearth"
    env = {**os.environ, "HEARTH_DB": str(db), "PYTHONPATH": os.pathsep.join([str(server_dir), str(REPO_ROOT)]),
           "AGENT_HTTP_PORT": str(port), "AGENT_PORT": str(port), "AGENT_SERVER_NAME": "hearth",
           "AGENT_MANIFEST_FILE": str(server_dir / "registries" / "manifest.hocon"), "AGENT_TOOL_PATH": "coded_tools"}
    with open(tmp_path / "hearth.log", "w", encoding="utf-8") as log:
        proc = subprocess.Popen([sys.executable, "-m", "common.ns_server"], env=env, cwd=REPO_ROOT,
                                stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 150
            digest = None
            while time.monotonic() < deadline and proc.poll() is None:
                digest = store.latest_digest("default")
                if digest:
                    break
                time.sleep(2)
            assert digest, f"no digest written; see {tmp_path / 'hearth.log'}"
            expected = ops.due_items(store, "default")["lines"]
            assert digest["text"].split("\n") == expected and 1 <= len(expected) <= 6
            names = httpx.get(f"{server_url(config, 'hearth')}/api/v1/list").text
            assert "hearth_reminders" in names
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
