"""Build generated server files (PLT-TOOL-010, ARC-REPO-001).

For each neuro-san server in config/sites.json, writes into build/servers/<server>/:
  registries/manifest.hocon   AGENT_MANIFEST_FILE
  registries/<network>.hocon  rendered networks (llm_config from .env, or the mock LLM)
  coded_tools/<network>/      coded tools (AGENT_TOOL_PATH=coded_tools, PYTHONPATH=build/servers/<server>)

Usage: uv run python scripts/build.py [--check] [--out DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pyhocon import ConfigFactory  # noqa: E402  (neuro-san dependency)

from common.config import BUILD_DIR, REPO_ROOT, ConfigError, load_config  # noqa: E402
from common.env import llm_settings, use_mock, use_scripted  # noqa: E402
from partners.booking import network as booking_network  # noqa: E402
from partners.combined import network as combined_network  # noqa: E402
from partners.booking.site import SiteError, has_site_data, load_site  # noqa: E402
from partners.shop import network as shop_network  # noqa: E402
from partners.shop.site import load_shop_site  # noqa: E402

MOCK_LLM = {"class": "neuro_san.test.llms.chat_mock_llm.ChatMockLlm", "model_name": "echo"}
PRIMARY_TIMEOUT_S = 30       # T-008: a main-model call slower than this goes to FALLBACK_MODEL
SCRIPTED_LLM = {"class": "common.testing.scripted_llm.ScriptedLlm", "model_name": "scripted"}


@dataclass(frozen=True)
class NetworkSource:
    server: str
    name: str
    hocon: Path | None             # template with @SERVER@ / @LLM_CONFIG@ placeholders
    coded_tools: Path | None       # directory copied to coded_tools/<name>/
    site: Any = None               # a partner's loaded site.json (a pair for booking+shop), rendered from it
    template: str = ""             # "booking", "shop" or "booking+shop" when site is set
    manifest: Any = True           # the manifest value: true, or a dict (ARC-REM-001 periodic)


def llm_config(settings: dict[str, str]) -> dict:
    """ARC-NET-002. The key is never written; neuro-san reads OPENAI_API_KEY from the env."""
    if use_scripted(settings):
        return dict(SCRIPTED_LLM)
    if use_mock(settings):
        return dict(MOCK_LLM)
    def one(model: str) -> dict:
        config = {
            "class": "openai",
            "model_name": model,
            "openai_api_base": settings["OPENAI_API_BASE"],
            "use_responses_api": False,
        }
        effort = (settings.get("REASONING_EFFORT") or "").strip()
        if effort:                               # T-008: "none" turns a reasoning model's thinking off
            config["reasoning_effort"] = effort
        return config

    primary = one(settings["MODEL"])
    fallback = (settings.get("FALLBACK_MODEL") or "").strip()
    if not fallback or fallback == settings["MODEL"]:
        return primary
    # T-008: a failed or stalled call on the main model is retried once on the fallback model.
    primary.update(request_timeout=PRIMARY_TIMEOUT_S, max_retries=1)
    return {"fallbacks": [primary, one(fallback)]}


PING_HOCON = REPO_ROOT / "common" / "networks" / "ping.hocon"
PING_TOOLS = REPO_ROOT / "common" / "coded_tools" / "ping"

# Real networks, added phase by phase: network name -> (hocon template, coded tools dir).
REAL_NETWORKS: dict[str, tuple[Path, Path | None]] = {
    "hearth_family_hub": (REPO_ROOT / "hearth" / "networks" / "hearth_family_hub.hocon",
                          REPO_ROOT / "hearth" / "coded_tools" / "hearth_family_hub"),
}


REMINDERS_HOCON = REPO_ROOT / "hearth" / "networks" / "hearth_reminders.hocon"
REMINDERS_TOOLS = REPO_ROOT / "hearth" / "coded_tools" / "hearth_reminders"

TEMPLATES = {"booking": booking_network, "shop": shop_network, "booking+shop": combined_network}


def partner_site(config: dict, site: dict) -> tuple[str, Any] | None:
    """A booking (Phase 3+), shop (Phase 5+) or booking+shop (Phase 7, Paws) partner with its
    site.json written gets its template: (kind, loaded site), where a booking+shop site is
    (booking view, shop view). Raises SiteError when site.json is invalid (build --check reports it)."""
    if site["kind"] not in TEMPLATES or not has_site_data(site["id"]):
        return None
    if site["kind"] == "booking":
        return "booking", load_site(site["id"], config)
    if site["kind"] == "shop":
        return "shop", load_shop_site(site["id"], config)
    return "booking+shop", (load_site(site["id"], config), load_shop_site(site["id"], config))


def network_sources(config: dict, problems: list[str] | None = None) -> list[NetworkSource]:
    """All networks to serve: a `ping` network on every server, plus each site's network.

    A site whose real network is not built yet gets a placeholder copy of the ping
    network under its own name, so its gateway and chat work end to end (M1).
    """
    sources = [NetworkSource(server, "ping", PING_HOCON, PING_TOOLS) for server in config["servers"]]
    for site in config["sites"]:
        try:
            found = partner_site(config, site)
        except SiteError as error:
            if problems is not None:
                problems.append(f"site.json {error}")
            found = None
        if found is not None:
            sources.append(NetworkSource(site["server"], site["network"], None, None, found[1], found[0]))
            continue
        hocon, tools = REAL_NETWORKS.get(site["network"], (PING_HOCON, PING_TOOLS))
        sources.append(NetworkSource(site["server"], site["network"], hocon, tools))
    hub = next(s for s in config["sites"] if s["kind"] == "hub")
    sources.append(NetworkSource(hub["server"], "hearth_reminders", REMINDERS_HOCON, REMINDERS_TOOLS,
                                 manifest=reminders_manifest()))
    return sources


REMINDERS_CRON = "30 6 * * *"     # 06:30 daily, the server's local clock (ARC-REM-001)
REMINDERS_TEXT = 'Write today\'s digest: call due_items {"save": true}'


def reminders_manifest(household_id: str = "default") -> dict[str, Any]:
    """The manifest entry that makes neuro-san run hearth_reminders on a schedule (T-602).

    neuro-san 0.7.27 (PeriodicManifestDictConfigFilter): `periodic` may be a cron string or
    one interaction dict {enable, cron_schedule, second_at_beginning, text, sly_data, metadata};
    the event initiator posts `text` and `sly_data` to the network's front agent, whose
    function declares "invocation": "event". REMINDERS_CRON overrides the schedule (tests).
    The text works for a real model and for the scripted mock alike.
    """
    return {"serve": True, "public": True, "periodic": {
        "enable": True, "cron_schedule": os.environ.get("REMINDERS_CRON") or REMINDERS_CRON,
        "second_at_beginning": False, "text": REMINDERS_TEXT,
        "sly_data": {"household_id": household_id}, "metadata": {"user_id": "system"}}}


def partner_values(config: dict, sites_dir: Path | None = None) -> dict[str, str]:
    """Partner enums and directory lines (PLT-ACT-004: enums built at build time from real data).
    Only partners with a site.json are offered, each with its tagline: a configured but unbuilt
    partner (Tier 3) has nothing to answer with, and a bare name misleads the model (T-008)."""
    sites_dir = sites_dir or REPO_ROOT / "partners" / "sites"
    values = {}
    for kind in ("booking", "shop"):
        sites = []
        for s in config["sites"]:
            path = sites_dir / s["id"] / "site.json"
            if kind in s["kind"].split("+") and path.exists():
                sites.append({**s, "tagline": json.loads(path.read_text(encoding="utf-8")).get("tagline", "")})
        values[f"@{kind.upper()}_PARTNERS@"] = json.dumps([s["id"] for s in sites])
        lines = [f"- {s['id']}: {s['name']}" + (f" ({s['tagline']})" if s["tagline"] else "") for s in sites]
        values[f"@{kind.upper()}_PARTNER_LINES@"] = "\n".join(lines)
    return values


def render(source: NetworkSource, llm: dict, extra: dict[str, str] | None = None) -> str:
    if source.site is not None:
        return TEMPLATES[source.template].render_network(source.site, llm)
    text = source.hocon.read_text(encoding="utf-8")
    text = text.replace("@SERVER@", source.server).replace("@LLM_CONFIG@", json.dumps(llm))
    for key, value in (extra or {}).items():
        text = text.replace(key, value)
    return text


def build(out_dir: Path, settings: dict[str, str]) -> list[str]:
    """Write all generated files under out_dir. Returns problems (empty = ok)."""
    problems: list[str] = []
    try:
        config = load_config()
    except ConfigError as error:
        return [f"config: {error}"]
    llm = llm_config(settings)
    servers_dir = out_dir / "servers"
    if servers_dir.exists():
        shutil.rmtree(servers_dir)

    by_server: dict[str, list[NetworkSource]] = {name: [] for name in config["servers"]}
    for source in network_sources(config, problems):
        by_server[source.server].append(source)

    for server, sources in by_server.items():
        registries = servers_dir / server / "registries"
        tools_root = servers_dir / server / "coded_tools"
        registries.mkdir(parents=True)
        tools_root.mkdir(parents=True)
        (tools_root / "__init__.py").write_text("", encoding="utf-8")
        manifest: dict[str, Any] = {}
        for source in sources:
            text = render(source, llm, partner_values(config))
            try:
                ConfigFactory.parse_string(text)
            except Exception as error:  # pyhocon raises several types
                problems.append(f"{server}/{source.name}.hocon: {error}")
                continue
            (registries / f"{source.name}.hocon").write_text(text, encoding="utf-8")
            manifest[f"{source.name}.hocon"] = source.manifest
            if source.site is not None:
                target = tools_root / source.name
                target.mkdir()
                (target / "__init__.py").write_text("", encoding="utf-8")
                site_id = source.site[0]["id"] if isinstance(source.site, tuple) else source.site["id"]
                for filename, text in TEMPLATES[source.template].shims(site_id).items():
                    (target / filename).write_text(text, encoding="utf-8")
            elif source.coded_tools:
                target = tools_root / source.name
                shutil.copytree(source.coded_tools, target,
                                ignore=shutil.ignore_patterns("__pycache__"))
                (target / "__init__.py").touch()
        header = "# Generated by scripts/build.py. Do not edit.\n"
        (registries / "manifest.hocon").write_text(
            header + json.dumps(manifest, indent=4, sort_keys=True) + "\n", encoding="utf-8")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="validate only; write nothing")
    parser.add_argument("--out", type=Path, default=BUILD_DIR)
    args = parser.parse_args(argv)
    settings = llm_settings()

    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            problems = build(Path(tmp), settings)
    else:
        problems = build(args.out, settings)

    for problem in problems:
        print(f"ERROR {problem}")
    mode = "mock LLM" if use_mock(settings) else f"model {settings['MODEL']}"
    if not problems:
        print(f"build {'check ' if args.check else ''}ok ({mode})")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
