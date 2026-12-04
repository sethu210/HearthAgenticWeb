"""SHP-NET-001/002, SHP-ACT, ARC-REPO-001, ARC-PARTNER-002, PLT-ACT-004: the rendered Larder
network and its per-site shim."""

import importlib.util
import json

import pytest
from pyhocon import ConfigFactory

from partners.shop.site import ALLERGENS, TAGS, load_shop_site
from scripts import build

MOCK = {"MODEL": "mock", "OPENAI_API_KEY": "", "OPENAI_API_BASE": "", "FALLBACK_MODEL": ""}
PII = {"name", "email", "phone", "address", "lastName", "firstName", "postcode"}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    assert build.build(out, MOCK) == []
    return out


@pytest.fixture(scope="module")
def larder(built):
    path = built / "servers" / "harrowmere" / "registries" / "harrowmere_larder.hocon"
    config = ConfigFactory.parse_file(str(path))
    return config, {tool["name"]: tool for tool in config["tools"]}


def test_shp_net_001_one_llm_agent_and_tool_agents(larder):
    config, tools = larder
    front = tools["harrowmere_larder_assistant"]
    assert front["tools"] == ["get_shop_info", "search_products", "get_delivery_slots", "price_basket", "hold_basket"]
    assert [name for name, tool in tools.items() if "instructions" in tool] == ["harrowmere_larder_assistant"]
    text = front["instructions"]
    assert text.strip().startswith("You are the assistant for Harrowmere Larder, a fictional grocer in Harrowmere, "
                                   "selling fruit and veg, bakery,")
    assert "You cannot help with: alcohol; prescriptions; cash on delivery; same-day orders after 12:00." in text
    assert "hold only the exact lines and slot it names" in text
    assert "You never place an order. A person confirms on this site's page" in text
    assert (config["max_execution_seconds"], config["max_steps"]) == (60, 20)


def test_shp_net_002_sample_queries(larder):
    config, _ = larder
    assert list(config["metadata"]["sample_queries"]) == load_shop_site("larder")["sampleQueries"]


def test_shp_act_schemas_have_no_personal_fields_and_fixed_enums(larder):
    _, tools = larder
    schemas = {name: tools[name]["function"]["parameters"] for name in
               ("search_products", "get_delivery_slots", "price_basket", "hold_basket")}
    text = json.dumps({k: v for k, v in schemas.items()})
    for field in PII:
        assert f'"{field}"' not in text
    search = schemas["search_products"]["properties"]
    assert search["freeFrom"]["items"]["enum"] == list(ALLERGENS) and search["tags"]["items"]["enum"] == list(TAGS)
    assert "giftWrap" not in schemas["price_basket"]["properties"]                  # the Larder has no gift wrap
    assert schemas["hold_basket"]["required"] == ["slotId", "expectedTotalP"]
    assert schemas["price_basket"]["properties"]["lines"]["maxItems"] == 30


def test_arc_repo_001_shim_binds_the_site(built):
    path = built / "servers" / "harrowmere" / "coded_tools" / "harrowmere_larder" / "shop_tools.py"
    spec = importlib.util.spec_from_file_location("larder_shim", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.HoldBasket.site_id == "larder"
    assert module.SearchProducts().invoke_sync({"terms": ["passata"]}, {})["results"][0]["productId"] == "passata_500g"
