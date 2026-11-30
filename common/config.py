"""Site configuration loader and validator (PLT-CFG-001/002, PTN-REG-001)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = REPO_ROOT / "config" / "sites.json"
BUILD_DIR = REPO_ROOT / "build"

KINDS = {"hub", "booking", "shop", "booking+shop"}
TIERS = ("mvp", "tier2", "tier3")
TIER_SELECT = {"mvp": {"mvp"}, "tier2": {"mvp", "tier2"}, "all": set(TIERS)}
PARTNER_KEYS = ("refPrefix", "phone")


class ConfigError(ValueError):
    """Raised when config/sites.json is invalid."""


def load_config(path: Path | None = None) -> dict[str, Any]:
    """Load and validate the site config. Raises ConfigError listing every problem."""
    path = path or CONFIG_PATH
    with open(path, encoding="utf-8") as handle:
        config = json.load(handle)
    errors = validate(config)
    if errors:
        raise ConfigError("; ".join(errors))
    return config


def validate(config: dict[str, Any]) -> list[str]:
    """Return a list of problems (empty when the config is valid)."""
    errors: list[str] = []
    servers = config.get("servers") or {}
    sites = config.get("sites") or []
    if not servers:
        errors.append("no servers defined")
    if not sites:
        errors.append("no sites defined")

    ports: dict[int, str] = {}
    for name, server in servers.items():
        port = server.get("port")
        if not isinstance(port, int):
            errors.append(f"server {name}: port must be an integer")
            continue
        _claim_port(ports, port, f"server {name}", errors)

    seen_ids: set[str] = set()
    seen_networks: set[str] = set()
    hubs = 0
    for index, site in enumerate(sites):
        label = site.get("id") or f"sites[{index}]"
        for key in ("id", "kind", "name", "tier", "port", "server", "network", "frontAgent"):
            if key not in site:
                errors.append(f"site {label}: missing {key}")
        if site.get("id") in seen_ids:
            errors.append(f"site {label}: duplicate id")
        seen_ids.add(site.get("id"))
        if site.get("network") in seen_networks:
            errors.append(f"site {label}: duplicate network {site.get('network')}")
        seen_networks.add(site.get("network"))
        if site.get("kind") not in KINDS:
            errors.append(f"site {label}: kind must be one of {sorted(KINDS)}")
        if site.get("tier") not in TIERS:
            errors.append(f"site {label}: tier must be one of {list(TIERS)}")
        if site.get("server") not in servers:
            errors.append(f"site {label}: unknown server {site.get('server')}")
        if isinstance(site.get("port"), int):
            _claim_port(ports, site["port"], f"site {label}", errors)
        else:
            errors.append(f"site {label}: port must be an integer")
        if site.get("kind") == "hub":
            hubs += 1
        else:
            for key in PARTNER_KEYS:
                if key not in site:
                    errors.append(f"site {label}: partner needs {key}")
    if hubs != 1:
        errors.append(f"exactly one hub site is required, found {hubs}")
    return errors


def _claim_port(ports: dict[int, str], port: int, owner: str, errors: list[str]) -> None:
    if port in ports:
        errors.append(f"{owner}: port {port} already used by {ports[port]}")
    ports[port] = owner


def get_site(config: dict[str, Any], site_id: str) -> dict[str, Any]:
    for site in config["sites"]:
        if site["id"] == site_id:
            return site
    raise KeyError(f"unknown site {site_id}")


def hub(config: dict[str, Any]) -> dict[str, Any]:
    return next(site for site in config["sites"] if site["kind"] == "hub")


def partners(config: dict[str, Any], tier: str = "all") -> list[dict[str, Any]]:
    tiers = TIER_SELECT[tier]
    return [s for s in config["sites"] if s["kind"] != "hub" and s["tier"] in tiers]


def sites_for_tier(config: dict[str, Any], tier: str = "all") -> list[dict[str, Any]]:
    return [hub(config)] + partners(config, tier)


def host(config: dict[str, Any]) -> str:
    return config.get("host", "127.0.0.1")


def site_origin(config: dict[str, Any], site: dict[str, Any]) -> str:
    return f"http://{host(config)}:{site['port']}"


def server_url(config: dict[str, Any], server_name: str) -> str:
    return f"http://{host(config)}:{config['servers'][server_name]['port']}"


def server_build_dir(server_name: str, build_dir: Path | None = None) -> Path:
    return (build_dir or BUILD_DIR) / "servers" / server_name


def manifest_path(server_name: str, build_dir: Path | None = None) -> Path:
    return server_build_dir(server_name, build_dir) / "registries" / "manifest.hocon"
