"""Shared base for Hearth's coded tools (HUB-ACT, PLT-ACT-001/002, ARC-NET-004).

Coded tools are thin wrappers over hearth.ops. The household comes from sly_data
(set by the gateway), never from the model's args. Unexpected errors become
{ok:false, reason:"internal_error"} and are logged without arguments (PLT-PRIV-004).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

from neuro_san.interfaces.coded_tool import CodedTool

from hearth.store import DEFAULT_DB, Store

log = logging.getLogger("hearth.tools")


def store() -> Store:
    """The household database; HEARTH_DB overrides (tests, scratch runs)."""
    return Store(os.environ.get("HEARTH_DB") or DEFAULT_DB)


class HearthTool(CodedTool):
    """Subclasses implement run(store, household_id, args) -> result dict."""

    def run(self, db: Store, household_id: str, args: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def run_with_sly(self, db: Store, household_id: str, args: dict[str, Any],
                     sly_data: dict[str, Any]) -> dict[str, Any]:
        """Tools that need more of sly_data (the relay: allowed_partners, turn_id) override this."""
        return self.run(db, household_id, args)

    def invoke_sync(self, args: dict[str, Any] | None, sly_data: dict[str, Any] | None) -> dict[str, Any]:
        household_id = (sly_data or {}).get("household_id")
        if not isinstance(household_id, str) or not household_id:
            return {"ok": False, "reason": "no_household"}
        try:
            db = store()
            if not db.exists(household_id):                 # HUB-ACT AC: unknown household first
                return {"ok": False, "reason": "no_household"}
            return self.run_with_sly(db, household_id, args if isinstance(args, dict) else {}, sly_data or {})
        except Exception:                                   # noqa: BLE001 (PLT-ACT-002)
            log.exception("coded tool %s failed", type(self).__name__)
            return {"ok": False, "reason": "internal_error"}

    async def async_invoke(self, args: dict[str, Any], sly_data: dict[str, Any]) -> Any:
        """Returns JSON text: models read it more reliably than a Python dict repr."""
        result = await asyncio.to_thread(self.invoke_sync, args, sly_data)
        return json.dumps(result, ensure_ascii=False)
