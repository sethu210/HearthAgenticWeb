"""Coded tool for the ping network (T-005). Copied into build/ by scripts/build.py."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from neuro_san.interfaces.coded_tool import CodedTool

LONDON = ZoneInfo("Europe/London")


def now_payload(now: datetime | None = None) -> dict[str, Any]:
    now = (now or datetime.now(LONDON)).astimezone(LONDON)
    return {
        "ok": True,
        "server": os.environ.get("AGENT_SERVER_NAME", "unknown"),
        "nowIso": now.isoformat(timespec="seconds"),
        "label": f"{now:%a} {now.day} {now:%b %Y %H:%M}",
    }


class ServerTime(CodedTool):
    async def async_invoke(self, args: dict[str, Any], sly_data: dict[str, Any]) -> Any:
        return now_payload()
