"""HUB-ACT-001..007 / ARC-NET-003/004 / PLT-ACT-002: coded tools, no LLM."""

import asyncio
import json

import pytest

from hearth import ops
from hearth.coded_tools.hearth_family_hub import hearth_tools as tools
from hearth.store import Store
from tests.hearth.conftest import TODAY

SLY = {"household_id": "default"}


@pytest.fixture
def db(isolated_hearth_db):
    store = Store(isolated_hearth_db)              # the same file the tools open (HEARTH_DB)
    ops.load_demo(store, "default", TODAY)
    return store


@pytest.mark.parametrize("tool", [tools.GetHouseholdOverview, tools.GetRecords, tools.FindFreeSlots,
                                  tools.AddTimelineItems, tools.UpdateRecord, tools.BookingPartnerCall])
@pytest.mark.parametrize("sly", [None, {}, {"household_id": ""}, {"household_id": 7}, {"household_id": "other"}])
def test_hub_act_no_household(db, tool, sly):
    result = tool().invoke_sync({"section": "pets"}, sly)
    assert result == {"ok": False, "reason": "no_household"}


def test_hub_act_household_comes_from_sly_data_not_args(db):
    result = tools.GetRecords().invoke_sync({"section": "pets", "household_id": "other"}, SLY)
    assert result["ok"] and result["records"][0]["name"] == "Biscuit"


def test_hub_act_reads_leave_document_unchanged(db):
    before = db.load("default")
    tools.GetHouseholdOverview().invoke_sync({}, SLY)
    tools.GetRecords().invoke_sync({"section": "money_summary"}, SLY)
    tools.FindFreeSlots().invoke_sync({"memberId": "m1", "candidates": [
        {"date": "2026-12-03", "start": "15:30", "end": "15:45"}]}, SLY)
    assert db.load("default") == before


def test_hub_act_004_write_and_undo_through_tool(db):
    result = tools.AddTimelineItems().invoke_sync({"items": [
        {"type": "task", "title": "Return consent slip", "date": "2026-12-02", "memberId": "m1"}]}, SLY)
    assert result["ok"] and result["undoId"]
    assert ops.undo(db, "default", result["undoId"])["ok"]


def test_hub_act_005_page_only_ops_unreachable(db):
    before = db.load("default")
    result = tools.UpdateRecord().invoke_sync({"op": "task_done", "id": "t1"}, SLY)
    assert result["reason"] == "unknown_op" and db.load("default") == before


def test_hub_act_007_relay_validates_partner_and_request(db):
    tool = tools.BookingPartnerCall()
    assert tool.invoke_sync({"partner": "larder", "request": "x"}, SLY)["reason"] == "unknown_partner"
    assert tool.invoke_sync({"partner": "dental", "request": "x" * 141}, SLY)["reason"] == "bad_request"
    assert tool.invoke_sync({"partner": "dental", "request": "check-up for 1 child aged 7"},
                            SLY)["reason"] == "not_allowed"        # consent comes from sly_data
    assert tools.ShopPartnerCall().invoke_sync({"partner": "paws", "request": "dog food"},
                                               SLY)["reason"] == "not_allowed"


def test_plt_act_002_unexpected_error_is_internal_error(db, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("disk on fire")
    monkeypatch.setattr(ops, "get_overview", boom)
    assert tools.GetHouseholdOverview().invoke_sync({}, SLY) == {"ok": False, "reason": "internal_error"}


def test_hub_act_async_invoke_returns_json_text(db):
    text = asyncio.run(tools.GetRecords().async_invoke({"section": "pets"}, SLY))
    assert json.loads(text)["records"][0]["name"] == "Biscuit"
    assert "£" in asyncio.run(tools.GetHouseholdOverview().async_invoke({}, SLY))   # not £
