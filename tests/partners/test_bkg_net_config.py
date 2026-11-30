"""BKG-NET-001/002, BKG-DATA-001, ARC-REPO-001, ARC-PARTNER-002, PLT-NET-*, PLT-ACT-004:
the rendered partner network, its per-site shim, and site.json validation."""

import copy
import importlib.util
import json

import pytest
from pyhocon import ConfigFactory

from partners.booking.site import load_site, validate_site
from scripts import build
from tests.partners.conftest import REAL_SITES

MOCK = {"MODEL": "mock", "OPENAI_API_KEY": "", "OPENAI_API_BASE": "", "FALLBACK_MODEL": ""}
PII = {"name", "email", "phone", "address", "lastName", "firstName", "postcode"}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("build")
    assert build.build(out, MOCK) == []
    return out


def network(built, site_id):
    site = load_site(site_id)
    path = built / "servers" / "hullbridge" / "registries" / f"{site['_reg']['network']}.hocon"
    config = ConfigFactory.parse_file(str(path))
    return site, config, {tool["name"]: tool for tool in config["tools"]}


@pytest.mark.parametrize("site_id", REAL_SITES)
def test_bkg_net_001_agents_and_tools(built, site_id):
    site, config, tools = network(built, site_id)
    front = site["_reg"]["frontAgent"]
    assert list(tools)[0] == front
    assert set(tools) == {front, "get_business_info", "find_slots", "hold_slot"}
    assert tools[front]["tools"] == ["get_business_info", "find_slots", "hold_slot"]   # no other networks
    params = tools[front]["function"]["parameters"]
    assert params["required"] == ["request"] and list(params["properties"]) == ["request"]   # PLT-NET-001
    assert config["max_execution_seconds"] == 60 and config["max_steps"] == 20               # PLT-NET-006


@pytest.mark.parametrize("site_id", REAL_SITES)
def test_bkg_net_001_instructions(built, site_id):
    site, _, tools = network(built, site_id)
    text = tools[site["_reg"]["frontAgent"]]["instructions"].strip()
    first = text.split("\n")[0]
    assert first.startswith(f"You are the assistant for {site['name']}, a fictional {site['businessKind']} in Hullbridge")
    assert "£" not in first and not any(ch.isdigit() for ch in first)                     # PLT-NET-005
    assert "Answer only from what your tools returned" in text and "I don't know" in text   # PLT-NET-002
    assert all(item in text for item in site["cannotDo"])
    order = [text.index(s) for s in ("You are the assistant", "You cannot help with",
                                     "When another site's assistant asks", "You never complete a booking")]
    assert order == sorted(order)
    assert len(text) <= 5000                                                                 # PLT-NET-004


@pytest.mark.parametrize("site_id", REAL_SITES)
def test_plt_act_004_enums_and_no_personal_fields(built, site_id):
    site, _, tools = network(built, site_id)
    services = [s["id"] for s in site["services"]]
    categories = [c["id"] for c in site["categories"]]
    for name in ("find_slots", "hold_slot"):
        props = tools[name]["function"]["parameters"]["properties"]
        assert props["serviceId"]["enum"] == services and props["category"]["enum"] == categories
        assert not PII & set(props), name
        for prop in props.values():
            if prop["type"] == "string" and "enum" not in prop:
                assert prop["maxLength"] <= 80
    assert tools["hold_slot"]["function"]["parameters"]["required"] == ["slotId", "serviceId", "category",
                                                                        "expectedPriceP"]


@pytest.mark.parametrize("site_id", REAL_SITES)
def test_bkg_net_002_sample_queries(built, site_id):
    site, config, _ = network(built, site_id)
    assert config["metadata"]["sample_queries"] == site["sampleQueries"]
    assert 4 <= len(site["sampleQueries"]) <= 6


@pytest.mark.parametrize("site_id", REAL_SITES)
def test_arc_repo_001_shim_binds_site(built, site_id):
    site, _, tools = network(built, site_id)
    path = built / "servers" / "hullbridge" / "coded_tools" / site["_reg"]["network"] / "booking_tools.py"
    spec = importlib.util.spec_from_file_location(f"shim_{site_id}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for tool in tools.values():
        if "class" in tool:
            file, cls = tool["class"].split(".")
            assert file == "booking_tools" and getattr(module, cls).site_id == site_id


def test_plt_tool_010_build_is_idempotent(tmp_path):
    def snapshot(root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}
    assert build.build(tmp_path, MOCK) == []
    first = snapshot(tmp_path)
    assert build.build(tmp_path, MOCK) == []
    assert snapshot(tmp_path) == first


def test_bkg_data_001_build_check_reports_bad_site_json(tmp_path, monkeypatch):
    from partners.booking import site as site_module
    bad_dir = tmp_path / "sites" / "dental"
    bad_dir.mkdir(parents=True)
    data = json.loads((site_module.SITES_DIR / "dental" / "site.json").read_text(encoding="utf-8"))
    data["phone"] = "020 7946 0000"
    (bad_dir / "site.json").write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(site_module, "SITES_DIR", tmp_path / "sites")
    problems = build.build(tmp_path / "out", MOCK)
    assert any("dental" in p and "drama range" in p for p in problems)


@pytest.mark.parametrize("site_id", REAL_SITES)
def test_bkg_data_001_real_sites_valid(site_id):
    load_site(site_id)                                  # raises SiteError if invalid


@pytest.mark.parametrize("change, message", [
    (lambda d: d.update(colour="blue"), "unknown key colour"),
    (lambda d: d.pop("rules"), "missing rules"),
    (lambda d: d.update(slotKind="table"), "slotKind"),
    (lambda d: d.update(email="hello@gmail.com"), "example domain"),
    (lambda d: d["services"][0]["pricesP"].pop("adult"), "pricesP"),
    (lambda d: d["services"][0].update(resources=["dr_nobody"]), "resources"),
    (lambda d: d["services"][0].update(categories=["teen"]), "categories"),
    (lambda d: d["hours"].append({"weekday": "Mon", "open": "09:00", "close": "10:00"}), "listed twice"),
    (lambda d: d["hours"].append({"weekday": "Sun", "open": "12:00", "close": "10:00"}), "open < close"),
    (lambda d: d.update(closedDates=["25/12/2026"]), "closedDates"),
    (lambda d: d.update(sampleQueries=["only one?"]), "sampleQueries"),
    (lambda d: d.update(seedBusyRate=1.5), "seedBusyRate"),
    (lambda d: d["rules"].update(bookAheadDays=0), "bookAheadDays"),
    (lambda d: d["services"][0].update(session={"capacity": 2, "sessions": []}), "session"),
])
def test_bkg_data_001_validator_refuses(change, message):
    from partners.booking.site import SITES_DIR
    data = json.loads((SITES_DIR / "dental" / "site.json").read_text(encoding="utf-8"))
    data = copy.deepcopy(data)
    change(data)
    problems = validate_site(data)
    assert any(message in p for p in problems), problems
