"""Partner booking state in SQLite: `data/partners/<id>.db`, tables holds + bookings (BKG-DATA-004).

Busy seed slots are computed, never stored. Each hold and booking stores its `claims`
(what it occupies) as JSON: {date, resource, start, end} in minutes. Every transaction
starts by expiring old holds (BKG-OPS-004: expiry is evaluated lazily on every read),
and runs as BEGIN IMMEDIATE so the gateway and the neuro-san server (two processes)
can't both hold the same slot.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from common.config import REPO_ROOT

DEFAULT_DIR = REPO_ROOT / "data" / "partners"

SCHEMA = """
CREATE TABLE IF NOT EXISTS holds (
    hold_id    TEXT PRIMARY KEY,
    slot_id    TEXT NOT NULL,
    service_id TEXT NOT NULL,
    category   TEXT NOT NULL,
    price_p    INTEGER NOT NULL,
    slot       TEXT NOT NULL,        -- JSON: the slot as find_slots returned it
    claims     TEXT NOT NULL,        -- JSON list
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('held', 'confirmed', 'declined', 'expired')),
    ref        TEXT
);
CREATE TABLE IF NOT EXISTS bookings (
    ref        TEXT PRIMARY KEY,
    slot_id    TEXT NOT NULL,
    service_id TEXT NOT NULL,
    category   TEXT NOT NULL,
    price_p    INTEGER NOT NULL,
    slot       TEXT NOT NULL,
    claims     TEXT NOT NULL,
    name       TEXT NOT NULL,        -- personal details stay here (PLT-PRIV-003)
    last_name  TEXT NOT NULL,
    email      TEXT NOT NULL,
    phone      TEXT NOT NULL DEFAULT '',
    notes      TEXT NOT NULL DEFAULT '',
    hold_id    TEXT,
    created_at TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('booked', 'cancelled'))
);
"""


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def data_dir() -> Path:
    """PARTNER_DATA_DIR overrides (tests, scratch runs)."""
    return Path(os.environ.get("PARTNER_DATA_DIR") or DEFAULT_DIR)


class BookingStore:
    _locks: dict[str, threading.Lock] = {}

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.lock = self._locks.setdefault(str(self.path.resolve()), threading.Lock())

    @classmethod
    def for_site(cls, site_id: str) -> "BookingStore":
        return cls(data_dir() / f"{site_id}.db")

    @contextmanager
    def tx(self, now: datetime) -> Iterator["Tx"]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock:
            conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
            conn.row_factory = sqlite3.Row
            try:
                conn.executescript(SCHEMA)
                conn.execute("BEGIN IMMEDIATE")
                tx = Tx(conn, now)
                tx.expire()
                yield tx
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()


class Tx:
    def __init__(self, conn: sqlite3.Connection, now: datetime) -> None:
        self.conn = conn
        self.now = now

    def expire(self) -> None:
        self.conn.execute("UPDATE holds SET status = 'expired' WHERE status = 'held' AND expires_at <= ?",
                          (iso(self.now),))

    def claims(self) -> list[dict[str, Any]]:
        """Everything that occupies a slot now: active holds and live bookings."""
        rows = self.conn.execute(
            "SELECT claims FROM holds WHERE status = 'held' "
            "UNION ALL SELECT claims FROM bookings WHERE status = 'booked'").fetchall()
        return [claim for row in rows for claim in json.loads(row["claims"])]

    # holds
    def insert_hold(self, hold: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO holds (hold_id, slot_id, service_id, category, price_p, slot, claims, created_at,"
            " expires_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'held')",
            (hold["holdId"], hold["slotId"], hold["serviceId"], hold["category"], hold["priceP"],
             json.dumps(hold["slot"]), json.dumps(hold["claims"]), iso(self.now), hold["expiresAt"]))

    def hold(self, hold_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM holds WHERE hold_id = ?", (hold_id,)).fetchone()
        if row is None:
            return None
        return {**dict(row), "slot": json.loads(row["slot"]), "claims": json.loads(row["claims"])}

    def set_hold_status(self, hold_id: str, status: str, ref: str | None = None) -> None:
        self.conn.execute("UPDATE holds SET status = ?, ref = ? WHERE hold_id = ?", (status, ref, hold_id))

    # bookings
    def ref_exists(self, ref: str) -> bool:
        return self.conn.execute("SELECT 1 FROM bookings WHERE ref = ?", (ref,)).fetchone() is not None

    def insert_booking(self, booking: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO bookings (ref, slot_id, service_id, category, price_p, slot, claims, name, last_name,"
            " email, phone, notes, hold_id, created_at, status)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'booked')",
            (booking["ref"], booking["slotId"], booking["serviceId"], booking["category"], booking["priceP"],
             json.dumps(booking["slot"]), json.dumps(booking["claims"]), booking["name"], booking["lastName"],
             booking["email"], booking["phone"], booking["notes"], booking.get("holdId"), iso(self.now)))

    def booking(self, ref: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM bookings WHERE ref = ?", (ref,)).fetchone()
        if row is None:
            return None
        return {**dict(row), "slot": json.loads(row["slot"])}

    def set_booking_status(self, ref: str, status: str) -> None:
        self.conn.execute("UPDATE bookings SET status = ? WHERE ref = ?", (status, ref))
