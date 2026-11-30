"""T-005: the ping coded tool reports Europe/London time."""

import asyncio
from datetime import datetime, timezone

from common.coded_tools.ping.ping_tools import ServerTime, now_payload


def test_ping_payload_uses_london_time_across_dst():
    winter = now_payload(datetime(2026, 12, 4, 9, 5, tzinfo=timezone.utc))
    summer = now_payload(datetime(2026, 7, 4, 9, 5, tzinfo=timezone.utc))
    assert winter["nowIso"] == "2026-12-04T09:05:00+00:00"
    assert summer["nowIso"] == "2026-07-04T10:05:00+01:00"
    assert winter["label"] == "Fri 4 Dec 2026 09:05"


def test_ping_tool_invoke():
    result = asyncio.run(ServerTime().async_invoke({}, {}))
    assert result["ok"] is True and "nowIso" in result
