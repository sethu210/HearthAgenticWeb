"""Shop state in SQLite: `data/partners/<id>.db` (SHP-DATA-004).

Tables (named so a booking+shop site, Paws, can share one database with the booking store):
  shop_holds  agent holds on a basket and a delivery slot (ARC-HITL-001), no personal data
  orders   placed orders; the delivery details stay here (PLT-PRIV-003)
  quotes   priced baskets the agent can hold by a short basketId (T-500), no personal data

Reserved stock and slot places are computed from active holds and placed orders (as the
booking store computes claims), so there is no separate stock table. Every transaction
expires old holds and quotes first and runs as BEGIN IMMEDIATE, so the gateway and the
neuro-san server can't both take the last item.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from partners.booking.store import data_dir, iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS shop_holds (
    hold_id    TEXT PRIMARY KEY,
    basket     TEXT NOT NULL,        -- JSON: priced lines and totals
    slot_id    TEXT NOT NULL,
    slot       TEXT NOT NULL,        -- JSON: the delivery slot
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('held', 'confirmed', 'declined', 'expired')),
    ref        TEXT
);
CREATE TABLE IF NOT EXISTS orders (
    ref        TEXT PRIMARY KEY,
    basket     TEXT NOT NULL,
    slot_id    TEXT NOT NULL,
    slot       TEXT NOT NULL,
    name       TEXT NOT NULL,
    address    TEXT NOT NULL,
    postcode   TEXT NOT NULL,        -- normalised, e.g. "ZZ99 9ZZ"
    phone      TEXT NOT NULL DEFAULT '',
    notes      TEXT NOT NULL DEFAULT '',
    hold_id    TEXT,
    created_at TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('placed'))
);
CREATE TABLE IF NOT EXISTS quotes (
    basket_id  TEXT PRIMARY KEY,
    lines      TEXT NOT NULL,        -- JSON: [{productId, variantId?, qty}]
    gift_wrap  INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""


class ShopStore:
    _locks: dict[str, threading.Lock] = {}

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.lock = self._locks.setdefault(str(self.path.resolve()), threading.Lock())

    @classmethod
    def for_site(cls, site_id: str) -> "ShopStore":
        return cls(data_dir() / f"{site_id}.db")

    @contextmanager
    def tx(self, now: datetime) -> Iterator["ShopTx"]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock:
            conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
            conn.row_factory = sqlite3.Row
            try:
                conn.executescript(SCHEMA)
                conn.execute("BEGIN IMMEDIATE")
                tx = ShopTx(conn, now)
                tx.expire()
                yield tx
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()


class ShopTx:
    def __init__(self, conn: sqlite3.Connection, now: datetime) -> None:
        self.conn = conn
        self.now = now

    def expire(self) -> None:
        stamp = iso(self.now)
        self.conn.execute("UPDATE shop_holds SET status = 'expired' WHERE status = 'held' AND expires_at <= ?", (stamp,))
        self.conn.execute("DELETE FROM quotes WHERE expires_at <= ?", (stamp,))

    def taken(self) -> list[tuple[dict[str, Any], str]]:
        """(basket, slotId) for everything that holds stock and a slot place now."""
        rows = self.conn.execute("SELECT basket, slot_id FROM shop_holds WHERE status = 'held' "
                                 "UNION ALL SELECT basket, slot_id FROM orders").fetchall()
        return [(json.loads(row["basket"]), row["slot_id"]) for row in rows]

    # quotes
    def quote_exists(self, basket_id: str) -> bool:
        return self.conn.execute("SELECT 1 FROM quotes WHERE basket_id = ?", (basket_id,)).fetchone() is not None

    def insert_quote(self, basket_id: str, lines: list[dict], gift_wrap: bool, expires_at: str) -> None:
        self.conn.execute("INSERT INTO quotes (basket_id, lines, gift_wrap, created_at, expires_at)"
                          " VALUES (?, ?, ?, ?, ?)",
                          (basket_id, json.dumps(lines), int(gift_wrap), iso(self.now), expires_at))

    def quote(self, basket_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM quotes WHERE basket_id = ?", (basket_id,)).fetchone()
        if row is None:
            return None
        return {"lines": json.loads(row["lines"]), "giftWrap": bool(row["gift_wrap"])}

    # holds
    def insert_hold(self, hold_id: str, basket: dict, slot: dict, expires_at: str) -> None:
        self.conn.execute("INSERT INTO shop_holds (hold_id, basket, slot_id, slot, created_at, expires_at, status)"
                          " VALUES (?, ?, ?, ?, ?, ?, 'held')",
                          (hold_id, json.dumps(basket), slot["slotId"], json.dumps(slot), iso(self.now), expires_at))

    def hold(self, hold_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM shop_holds WHERE hold_id = ?", (hold_id,)).fetchone()
        if row is None:
            return None
        return {**dict(row), "basket": json.loads(row["basket"]), "slot": json.loads(row["slot"])}

    def set_hold_status(self, hold_id: str, status: str, ref: str | None = None) -> None:
        self.conn.execute("UPDATE shop_holds SET status = ?, ref = ? WHERE hold_id = ?", (status, ref, hold_id))

    # orders
    def ref_exists(self, ref: str) -> bool:
        return self.conn.execute("SELECT 1 FROM orders WHERE ref = ?", (ref,)).fetchone() is not None

    def insert_order(self, order: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO orders (ref, basket, slot_id, slot, name, address, postcode, phone, notes, hold_id,"
            " created_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'placed')",
            (order["ref"], json.dumps(order["basket"]), order["slot"]["slotId"], json.dumps(order["slot"]),
             order["name"], order["address"], order["postcode"], order["phone"], order["notes"],
             order.get("holdId"), iso(self.now)))

    def order(self, ref: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM orders WHERE ref = ?", (ref,)).fetchone()
        if row is None:
            return None
        return {**dict(row), "basket": json.loads(row["basket"]), "slot": json.loads(row["slot"])}
