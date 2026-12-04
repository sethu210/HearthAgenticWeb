"""HUB-NET-001..005, HUB-ACT limits, PLT-NET-001..006: the rendered hearth_family_hub network."""

import inspect
import re

import pytest
from pyhocon import ConfigFactory

from common.config import load_config
from hearth.coded_tools.hearth_family_hub import hearth_tools
from scripts import build

MOCK = {"MODEL": "mock", "OPENAI_API_KEY": "", "OPENAI_API_BASE": "", "FALLBACK_MODEL": ""}
SPECIALISTS = {"school_letter_reader", "appointments_agent", "shopping_agent"}
HUB_TOOLS = {"get_household_overview", "get_records", "find_free_slots", "add_timeline_items", "update_record"}


@pytest.fixture(scope="module")
def network(tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    assert build.build(out, MOCK) == []
    config = ConfigFactory.parse_file(str(out / "servers/hearth/registries/hearth_family_hub.hocon"))
    return {tool["name"]: tool for tool in config["tools"]}, config


def test_hub_net_001_agents_and_tools(network):
    tools, config = network
    names = list(tools)
    assert names[0] == "hearth_assistant"                                   # front agent first
    assert set(tools["hearth_assistant"]["tools"]) == SPECIALISTS | HUB_TOOLS
    assert tools["appointments_agent"]["tools"] == ["booking_partner_call"]
    assert tools["shopping_agent"]["tools"] == ["shop_partner_call"]
    assert "tools" not in tools["school_letter_reader"]


def test_hub_net_001_classes_resolve(network):
    tools, _ = network
    for name, tool in tools.items():
        if "class" in tool:
            module, cls = tool["class"].split(".")
            assert module == "hearth_tools"
            assert inspect.isclass(getattr(hearth_tools, cls)), name


def test_hub_act_007_partner_enums_from_config(network):
    """PLT-ACT-004: configured partners that are built (have a site.json)."""
    from scripts.build import REPO_ROOT
    tools, _ = network
    sites = [s for s in load_config()["sites"]
             if (REPO_ROOT / "partners" / "sites" / s["id"] / "site.json").exists()]
    booking = tools["booking_partner_call"]["function"]["parameters"]["properties"]["partner"]["enum"]
    shop = tools["shop_partner_call"]["function"]["parameters"]["properties"]["partner"]["enum"]
    assert set(booking) == {s["id"] for s in sites if "booking" in s["kind"]}
    assert set(shop) == {s["id"] for s in sites if "shop" in s["kind"]}
    assert "paws" in booking and "paws" in shop                             # HUB-NET-001


def test_plt_net_001_llm_agents_take_one_request_string(network):
    tools, _ = network
    for name, tool in tools.items():
        if "class" in tool:
            continue
        params = tool["function"]["parameters"]
        assert params["required"] == ["request"], name
        assert params["properties"]["request"]["type"] == "string", name


def test_coded_tools_have_at_least_one_parameter(network):
    """neuro-san rejects a tool whose parameters have no properties (found in T-202)."""
    tools, _ = network
    for name, tool in tools.items():
        if "class" in tool:
            assert len(tool["function"]["parameters"]["properties"]) >= 1, name


def test_plt_net_004_instructions_at_most_5000_chars(network):
    tools, _ = network
    for name, tool in tools.items():
        if "instructions" in tool:
            assert len(tool["instructions"]) <= 5000, (name, len(tool["instructions"]))


def test_hub_act_tool_descriptions_at_most_7000_chars_per_agent(network):
    tools, _ = network
    for name, tool in tools.items():
        callable_tools = tool.get("tools", [])
        total = sum(len(tools[t]["function"]["description"]) for t in callable_tools)
        assert total <= 7000, (name, total)


def test_hub_net_002_front_instructions_order_and_card_rules(network):
    tools, _ = network
    text = tools["hearth_assistant"]["instructions"]
    first = text.strip().split("\n")[0]
    assert first.startswith("You are Hearth, a family organiser that helps a UK parent with school dates")
    assert not re.search(r"£|\d{1,2}:\d{2}", first)                           # PLT-NET-005
    positions = [text.index(h) for h in ("Grounding", "You cannot", "How to work", "Answers and cards")]
    assert positions == sorted(positions)
    assert "I don't know" in text and "```cards" in text
    assert '"type":"choice"' in text
    # T-403: Hearth's gateway adds confirm and allow cards from what the relay recorded.
    assert "Hearth adds the confirm card" in text and "write only choice cards" in text


def test_hub_net_003_cannot_do_list(network):
    tools, _ = network
    text = tools["hearth_assistant"]["instructions"].lower()
    for phrase in ("read email", "send messages", "pay anything", "parentpay", "switch suppliers",
                   "nhs app", "except the harrowmere", "confirms on the business's own page"):
        assert phrase in text, phrase


def test_hub_net_002_specialists_partner_rule(network):
    tools, _ = network
    for name in ("appointments_agent", "shopping_agent"):
        text = tools[name]["instructions"]
        assert "without names" in text and "140 characters" in text and "Answer only from" in text
    assert "- dental: Harrowmere Family Dental" in tools["appointments_agent"]["instructions"]
    assert "- larder: Harrowmere Larder" in tools["shopping_agent"]["instructions"]


def test_hub_net_004_delegation_rules(network):
    tools, _ = network
    text = tools["hearth_assistant"]["instructions"]
    assert "without names" in text and "find_free_slots" in text and "later message" in text


def test_hub_net_005_sample_queries(network):
    _, config = network
    queries = config["metadata"]["sample_queries"]
    assert 4 <= len(queries) <= 6
    assert "Pay the school trip for me." in queries


def test_plt_net_006_limits(network):
    _, config = network
    assert config["max_execution_seconds"] == 120
    assert config["max_steps"] <= 60


def test_school_letter_reader_output_format(network):
    tools, _ = network
    text = tools["school_letter_reader"]["instructions"]
    assert "type | date | time | title | kind | amount | member hint" in text
    for term in ("INSET", "non-uniform", "ParentPay", "consent", "PE kit", "half term", "date unclear"):
        assert term in text
