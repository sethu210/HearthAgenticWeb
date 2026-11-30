"""SQLite persistence and undo (HUB-DATA-001/003, HUB-OPS-001/003, ARC-PRIV-001).

One JSON document per household in `household(id, doc, version)`. Every change goes
through Store.mutate(): copy, change, validate, version + 1, save, all in one
transaction. Undo entries are computed by diffing before/after per record, so any
mutation can be undoable without per-operation bookkeeping.
"""

from __future__ import annotations

import copy
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from common.config import REPO_ROOT
from hearth.schema import SECTIONS, VALUE_SECTIONS, SchemaError, validate_doc

DEFAULT_DB = REPO_ROOT / "data" / "hearth.db"
HOUSEHOLD_ID = "default"           # local hosting: one household (HUB-DATA-001)
WATCH_SCHEMA = """CREATE TABLE IF NOT EXISTS hold_watches (
    hold_id      TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    partner      TEXT NOT NULL,
    record_id    TEXT,            -- the Hearth check-up this is for; never sent to the partner
    turn_id      TEXT,            -- the chat turn that made the hold (confirm card)
    summary      TEXT NOT NULL,
    price_label  TEXT NOT NULL,
    confirm_url  TEXT NOT NULL,
    date_iso     TEXT,
    created_at   TEXT NOT NULL,
    checked_at   TEXT,
    status       TEXT NOT NULL,   -- held | confirmed | declined | expired | unknown
    ref          TEXT,
    undo_id      TEXT
)"""
UNDO_LIMIT = 20
MONEY_UNDO_KEYS = ("budgets", "overrides", "meters")      # transactions are too big to snapshot

Result = dict[str, Any]
Mutator = Callable[[dict], Result]


def refusal(reason: str, field: str | None = None, **extra: Any) -> Result:
    result: Result = {"ok": False, "reason": reason}
    if field:
        result["field"] = field
    result.update(extra)
    return result


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str = DEFAULT_DB) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS household "
                       "(id TEXT PRIMARY KEY, doc TEXT NOT NULL, version INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS digests (household_id TEXT NOT NULL, "
                       "at TEXT NOT NULL, text TEXT NOT NULL)")
            db.execute(WATCH_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            yield db
        finally:
            db.close()

    # ------------------------------------------------------------------ reads

    def load(self, household_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT doc FROM household WHERE id = ?", (household_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def exists(self, household_id: str) -> bool:
        return self.load(household_id) is not None

    def latest_digest(self, household_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT at, text FROM digests WHERE household_id = ? "
                             "ORDER BY at DESC, rowid DESC LIMIT 1", (household_id,)).fetchone()
        return {"at": row[0], "text": row[1]} if row else None

    # ------------------------------------------------------------------ writes

    def replace(self, household_id: str, doc: dict) -> Result:
        """Import / seed / start empty: validate, keep the version increasing, clear undo."""
        doc = copy.deepcopy(doc)
        doc["undo"] = []
        try:
            validate_doc(doc)
        except SchemaError as error:
            return refusal(error.reason, error.field)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT version FROM household WHERE id = ?", (household_id,)).fetchone()
            doc["version"] = (row[0] + 1) if row else 0
            self._write(db, household_id, doc)
            db.execute("COMMIT")
        return {"ok": True, "version": doc["version"]}

    def mutate(self, household_id: str, change: Mutator, *, undo_label: str | None = None) -> Result:
        """HUB-OPS-001. `change` edits a copy and returns {ok:true, ...} or a refusal.
        Refusals and invalid results leave the stored document untouched."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute("SELECT doc FROM household WHERE id = ?", (household_id,)).fetchone()
                if not row:
                    return refusal("no_household")
                before = json.loads(row[0])
                after = copy.deepcopy(before)
                result = change(after)
                if not result.get("ok"):
                    return result
                try:
                    validate_doc(after)
                except SchemaError as error:
                    return refusal(error.reason, error.field)
                after["version"] = before["version"] + 1
                if undo_label:
                    changes = diff(before, after)
                    if changes:
                        undo_id = f"u{after['version']}"
                        after["undo"] = (after["undo"] + [{"id": undo_id, "at": now_iso(),
                                                           "label": undo_label,
                                                           "changes": changes}])[-UNDO_LIMIT:]
                        result["undoId"] = undo_id
                self._write(db, household_id, after)
                db.execute("COMMIT")
                return {**result, "version": after["version"]}
            finally:
                if db.in_transaction:
                    db.execute("ROLLBACK")

    def undo(self, household_id: str, undo_id: str) -> Result:
        """HUB-OPS-003. Restores the records an entry changed, if they're unchanged since."""
        def change(doc: dict) -> Result:
            entry = next((u for u in doc["undo"] if u["id"] == undo_id), None)
            if entry is None:
                return refusal("unknown_undo", "undoId")
            for item in entry["changes"]:
                if current_value(doc, item) != item["after"]:
                    return refusal("changed_since", item["section"])
            for item in reversed(entry["changes"]):
                restore(doc, item)
            doc["undo"] = [u for u in doc["undo"] if u["id"] != undo_id]
            return {"ok": True, "undone": undo_id, "label": entry["label"]}
        return self.mutate(household_id, change)

    def add_digest(self, household_id: str, text: str, keep: int = 30) -> None:
        """ARC-REM-001: one digest per run; only the latest `keep` are kept."""
        with self._connect() as db:
            db.execute("INSERT INTO digests VALUES (?, ?, ?)", (household_id, now_iso(), text))
            db.execute("DELETE FROM digests WHERE household_id = ? AND rowid NOT IN (SELECT rowid FROM digests "
                       "WHERE household_id = ? ORDER BY at DESC, rowid DESC LIMIT ?)",
                       (household_id, household_id, keep))

    def delete_all(self, household_id: str) -> None:
        """HUB-DATA-003: the household row (with its receipt) and digests."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM household WHERE id = ?", (household_id,))
            db.execute("DELETE FROM digests WHERE household_id = ?", (household_id,))
            db.execute("DELETE FROM hold_watches WHERE household_id = ?", (household_id,))
            db.execute("COMMIT")
            db.execute("VACUUM")

    # ------------------------------------------------------------ hold watches (ARC-HITL-003)
    # The relay (in the neuro-san server process) adds a row for each hold a partner returns;
    # the gateway's watcher polls the partner and logs confirmed bookings.

    def add_watch(self, watch: dict[str, Any]) -> None:
        with self._connect() as db:
            db.execute("INSERT OR IGNORE INTO hold_watches (hold_id, household_id, partner, record_id, turn_id,"
                       " summary, price_label, confirm_url, date_iso, created_at, status)"
                       " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'held')",
                       (watch["holdId"], watch["householdId"], watch["partner"], watch.get("recordId"),
                        watch.get("turnId"), watch["summary"], watch["priceLabel"], watch["confirmUrl"],
                        watch.get("dateIso"), watch.get("createdAt") or now_iso()))

    def watches(self, household_id: str | None = None, *, status: str | None = None,
                turn_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        query, params = "SELECT * FROM hold_watches WHERE 1=1", []
        for column, value in (("household_id", household_id), ("status", status), ("turn_id", turn_id)):
            if value is not None:
                query += f" AND {column} = ?"
                params.append(value)
        query += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
        params.append(limit)
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(query, params).fetchall()]

    def update_watch(self, hold_id: str, **fields: Any) -> None:
        allowed = {"status", "ref", "undo_id", "checked_at"}
        sets = {k: v for k, v in fields.items() if k in allowed}
        with self._connect() as db:
            db.execute(f"UPDATE hold_watches SET {', '.join(f'{k} = ?' for k in sets)} WHERE hold_id = ?",
                       (*sets.values(), hold_id))

    @staticmethod
    def _write(db: sqlite3.Connection, household_id: str, doc: dict) -> None:
        db.execute("INSERT INTO household (id, doc, version) VALUES (?, ?, ?) "
                   "ON CONFLICT(id) DO UPDATE SET doc = excluded.doc, version = excluded.version",
                   (household_id, json.dumps(doc, ensure_ascii=False, separators=(",", ":")),
                    doc["version"]))


# ---------------------------------------------------------------------- undo diffs

def diff(before: dict, after: dict) -> list[dict]:
    """Per-record changes: {section, id, index, before, after}, or whole-value changes
    {section, key?, before, after} for value sections and money sub-keys."""
    changes: list[dict] = []
    for section in SECTIONS:
        old = {r["id"]: (i, r) for i, r in enumerate(before[section])}
        new = {r["id"]: (i, r) for i, r in enumerate(after[section])}
        for record_id in old.keys() | new.keys():
            o, n = old.get(record_id), new.get(record_id)
            if (o and o[1]) != (n and n[1]):
                changes.append({"section": section, "id": record_id,
                                "index": o[0] if o else None,
                                "before": o[1] if o else None, "after": n[1] if n else None})
    for section in VALUE_SECTIONS:
        if before[section] != after[section]:
            changes.append({"section": section, "before": before[section], "after": after[section]})
    for key in MONEY_UNDO_KEYS:
        if before["money"].get(key) != after["money"].get(key):
            changes.append({"section": "money", "key": key, "before": before["money"].get(key),
                            "after": after["money"].get(key)})
    changes.sort(key=lambda c: (c["section"], c.get("index") is None, c.get("index") or 0))
    return changes


def current_value(doc: dict, item: dict) -> Any:
    if item["section"] == "money":
        return doc["money"].get(item["key"])
    if "id" in item:
        return next((r for r in doc[item["section"]] if r["id"] == item["id"]), None)
    return doc[item["section"]]


def restore(doc: dict, item: dict) -> None:
    section = item["section"]
    if section == "money":
        doc["money"][item["key"]] = item["before"]
        return
    if "id" not in item:
        doc[section] = item["before"]
        return
    records = doc[section]
    position = next((i for i, r in enumerate(records) if r["id"] == item["id"]), None)
    if item["before"] is None:
        if position is not None:
            records.pop(position)
    elif position is not None:
        records[position] = item["before"]
    else:
        records.insert(min(item["index"], len(records)), item["before"])
