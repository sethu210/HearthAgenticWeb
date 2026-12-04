"""Reset local state for a clean demo take (T-804, DESIGN.md section 4).

Usage: uv run python scripts/demo_reset.py      (with run_all.py stopped)

- Hearth: deletes the household (with its receipt, digests and hold watches) and loads the demo
  family again, dated from today. Allowed partners start empty, so step 4 shows the consent card.
- Partners: moves each data/partners/<id>.db into data/partners/old/<timestamp>/, so bookings,
  orders and holds start empty. Nothing is deleted. The gateways create fresh files on start.
HEARTH_DB and PARTNER_DATA_DIR are honoured. Chat sessions live in memory: restarting clears them.
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common.config import host, load_config  # noqa: E402
from hearth import ops  # noqa: E402
from hearth.seed import demo_letter  # noqa: E402
from hearth.store import DEFAULT_DB, HOUSEHOLD_ID, Store  # noqa: E402
from partners.booking.store import data_dir  # noqa: E402


def busy_ports(config: dict) -> list[int]:
    ports = [s["port"] for s in config["sites"]] + [s["port"] for s in config["servers"].values()]
    busy = []
    for port in ports:
        with socket.socket() as sock:
            sock.settimeout(0.3)
            if sock.connect_ex((host(config), port)) == 0:
                busy.append(port)
    return busy


def reset(hearth_db: Path, partner_dir: Path, now: datetime | None = None) -> dict:
    store = Store(hearth_db)
    ops.delete_all(store, HOUSEHOLD_ID)
    ops.load_demo(store, HOUSEHOLD_ID)
    moved = []
    files = sorted(partner_dir.glob("*.db")) if partner_dir.exists() else []
    if files:
        backup = partner_dir / "old" / (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
        backup.mkdir(parents=True, exist_ok=True)
        for path in files:
            for extra in (path, Path(f"{path}-wal"), Path(f"{path}-shm")):
                if extra.exists():
                    extra.rename(backup / extra.name)
            moved.append(path.name)
    return {"hearth": str(hearth_db), "moved": moved}


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args(argv)
    config = load_config()
    busy = busy_ports(config)
    if busy:
        print(f"Stop run_all.py first: ports in use: {', '.join(map(str, busy))}.")
        return 1
    result = reset(Path(os.environ.get("HEARTH_DB") or DEFAULT_DB), data_dir())
    print(f"Hearth: demo family loaded into {result['hearth']}; no partners allowed yet.")
    print(f"Partners: moved {', '.join(result['moved']) or 'nothing'} to data/partners/old/.")
    print("\nStep 3 letter (paste into the assistant):")
    print(demo_letter())
    return 0


if __name__ == "__main__":
    sys.exit(main())
