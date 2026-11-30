"""PLT-CFG-001/002, PTN-REG-001: config/sites.json is valid and matches the spec registry."""

import copy
import re

import pytest

from common.config import REPO_ROOT, load_config, partners, sites_for_tier, validate


@pytest.fixture(scope="module")
def config():
    return load_config()


def registry_rows():
    """Parse the PTN-REG table in specs/40-partner-sites.md."""
    text = (REPO_ROOT / "specs" / "40-partner-sites.md").read_text(encoding="utf-8")
    rows = []
    for line in text.splitlines():
        if re.match(r"^\| \d+ \| `", line):
            cells = [c.strip().strip("`") for c in line.strip("|").split("|")]
            rows.append({"id": cells[1], "name": cells[2], "tier": cells[4],
                         "port": int(cells[5].rsplit(":", 1)[1]), "network": cells[6],
                         "frontAgent": cells[7], "refPrefix": cells[8], "phone": cells[9]})
    return rows


def test_plt_cfg_001_valid(config):
    assert validate(config) == []
    assert len(config["sites"]) == 12


def test_ptn_reg_001_matches_spec_table(config):
    rows = registry_rows()
    assert len(rows) == 11
    by_id = {s["id"]: s for s in partners(config)}
    for row in rows:
        site = by_id[row["id"]]
        for key, value in row.items():
            assert site[key] == value, (row["id"], key)


def test_plt_orig_001_ports(config):
    assert config["servers"]["hearth"]["port"] == 8200
    assert config["servers"]["hullbridge"]["port"] == 8300
    hub = next(s for s in config["sites"] if s["kind"] == "hub")
    assert hub["port"] == 8080 and hub["server"] == "hearth"


def test_plt_cfg_002_tier_selection(config):
    assert [s["id"] for s in sites_for_tier(config, "mvp")] == ["hearth", "dental", "larder"]
    assert len(sites_for_tier(config, "tier2")) == 6
    assert len(sites_for_tier(config, "all")) == 12


@pytest.mark.parametrize("mutate, message", [
    (lambda c: c["sites"][1].update(port=8080), "already used"),
    (lambda c: c["sites"][2].update(id="dental"), "duplicate id"),
    (lambda c: c["sites"][1].update(server="nowhere"), "unknown server"),
    (lambda c: c["sites"][1].update(kind="cafe"), "kind must be"),
    (lambda c: c["sites"][1].pop("refPrefix"), "needs refPrefix"),
    (lambda c: c["sites"][1].update(kind="hub"), "exactly one hub"),
])
def test_plt_cfg_001_rejects_bad_config(config, mutate, message):
    bad = copy.deepcopy(config)
    mutate(bad)
    assert any(message in error for error in validate(bad))
