"""PLT-TOOL-010 / ARC-REPO-001 / ARC-NET-002: generated server files."""

import json

from pyhocon import ConfigFactory

from scripts import build

MOCK = {"MODEL": "mock", "OPENAI_API_KEY": "", "OPENAI_API_BASE": "", "FALLBACK_MODEL": ""}
REAL = {"MODEL": "alibaba/qwen3.8-flash", "OPENAI_API_KEY": "sk-secret-value",
        "OPENAI_API_BASE": "https://api.otari.ai/api/v1", "FALLBACK_MODEL": ""}


def read_tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_plt_tool_010_writes_both_servers(tmp_path):
    assert build.build(tmp_path, MOCK) == []
    for server in ("hearth", "harrowmere"):
        registries = tmp_path / "servers" / server / "registries"
        manifest = ConfigFactory.parse_file(str(registries / "manifest.hocon"))
        assert manifest.get('"ping.hocon"') is True
        ping = ConfigFactory.parse_file(str(registries / "ping.hocon"))
        assert server in ping.get("metadata.description")
        assert (tmp_path / "servers" / server / "coded_tools" / "ping" / "ping_tools.py").exists()


def test_plt_tool_010_every_site_network_served_on_its_server(tmp_path):
    from common.config import load_config
    build.build(tmp_path, MOCK)
    for site in load_config()["sites"]:
        registries = tmp_path / "servers" / site["server"] / "registries"
        manifest = ConfigFactory.parse_file(str(registries / "manifest.hocon"))
        assert manifest.get(f'"{site["network"]}.hocon"') is True, site["id"]
        assert (tmp_path / "servers" / site["server"] / "coded_tools" / site["network"]).is_dir()
    hearth = (tmp_path / "servers/hearth/registries/manifest.hocon").read_text(encoding="utf-8")
    assert "harrowmere_family_dental" not in hearth          # ARC-TOP-001: split by server


def test_plt_tool_010_idempotent(tmp_path):
    build.build(tmp_path, MOCK)
    first = read_tree(tmp_path)
    build.build(tmp_path, MOCK)
    assert read_tree(tmp_path) == first


def test_arc_net_002_mock_and_real_llm_config(tmp_path):
    build.build(tmp_path, MOCK)
    ping = ConfigFactory.parse_file(str(tmp_path / "servers/hearth/registries/ping.hocon"))
    assert ping.get("llm_config.class").endswith("ChatMockLlm")

    build.build(tmp_path, REAL)
    text = (tmp_path / "servers/hearth/registries/ping.hocon").read_text(encoding="utf-8")
    ping = ConfigFactory.parse_string(text)
    assert ping.get("llm_config.class") == "openai"
    assert ping.get("llm_config.model_name") == REAL["MODEL"]
    assert ping.get("llm_config.use_responses_api") is False
    assert "sk-secret-value" not in text          # PLT-REPO-003: key never written
    assert "reasoning_effort" not in ping.get("llm_config")   # unset: the model's default


def test_arc_net_002_reasoning_effort_passed_when_set(tmp_path):
    build.build(tmp_path, {**REAL, "REASONING_EFFORT": "none"})
    for server, network in (("hearth", "hearth_family_hub"), ("harrowmere", "harrowmere_family_dental")):
        hocon = ConfigFactory.parse_file(str(tmp_path / f"servers/{server}/registries/{network}.hocon"))
        assert hocon.get("llm_config.reasoning_effort") == "none", network


def test_plt_tool_010_check_mode_writes_nothing(tmp_path):
    out = tmp_path / "out"
    assert build.main(["--check", "--out", str(out)]) == 0
    assert not out.exists()


def test_plt_act_004_partner_lists_only_built_sites_with_taglines():
    from common.config import load_config
    values = build.partner_values(load_config())
    booking = json.loads(values["@BOOKING_PARTNERS@"])
    assert "leisure" in booking and "littlenest" not in booking          # Tier 3: no site.json yet
    assert "- leisure: Harrowmere Leisure (Swimming, football and holiday clubs" in values["@BOOKING_PARTNER_LINES@"]
    assert "Little Nest" not in values["@BOOKING_PARTNER_LINES@"]
    assert json.loads(values["@SHOP_PARTNERS@"]) == ["larder", "outfitters", "paws"]


def test_arc_net_002_fallback_model_when_set(tmp_path):
    """T-008: FALLBACK_MODEL gives neuro-san a fallbacks list; a slow main call times out and falls over."""
    build.build(tmp_path, {**REAL, "REASONING_EFFORT": "none", "FALLBACK_MODEL": "deepseek/deepseek-v4.1-flash"})
    text = (tmp_path / "servers/harrowmere/registries/harrowmere_family_dental.hocon").read_text(encoding="utf-8")
    primary, fallback = ConfigFactory.parse_string(text).get("llm_config.fallbacks")
    assert primary["model_name"] == REAL["MODEL"] and primary["request_timeout"] == build.PRIMARY_TIMEOUT_S
    assert primary["max_retries"] == 1
    assert fallback["model_name"] == "deepseek/deepseek-v4.1-flash" and fallback["reasoning_effort"] == "none"
    assert fallback["openai_api_base"] == REAL["OPENAI_API_BASE"] and "sk-secret-value" not in text
    build.build(tmp_path, {**REAL, "FALLBACK_MODEL": REAL["MODEL"]})      # same model: no list
    ping = ConfigFactory.parse_file(str(tmp_path / "servers/hearth/registries/ping.hocon"))
    assert "fallbacks" not in ping.get("llm_config")
