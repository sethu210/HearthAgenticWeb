"""PLT-A11Y-001 (T-802): text colour contrast >= 4.5:1 on every site, including white on the
theme primary. The pairs are the colour/background combinations the CSS actually uses
(common/web/base.css, common/web/partner.css, hearth/web/styles.css)."""

import re
from pathlib import Path

import pytest

from common.config import REPO_ROOT

MIN = 4.5
BASE = REPO_ROOT / "common" / "web" / "base.css"
HEARTH = REPO_ROOT / "hearth" / "web" / "styles.css"
THEMES = sorted((REPO_ROOT / "partners" / "sites").glob("*/theme.css"))

# (foreground, background): variable names, or literal colours.
SHARED_PAIRS = [
    ("on-primary", "primary"),          # header, buttons, chat bubble, confirm link
    ("text", "bg"), ("text", "surface"),
    ("muted", "bg"), ("muted", "surface"),
    ("primary", "bg"), ("primary", "surface"),   # links, quiet buttons, choices
    ("error", "bg"), ("error", "surface"),
    ("#ffffff", "error"),               # danger buttons, error toast
    ("error", "#fdecec"),               # chat error
]
PARTNER_PAIRS = [("text", "accent-soft"), ("muted", "accent-soft"), ("primary", "accent-soft")]
HEARTH_PAIRS = [("error", "overdue-bg"), ("soon", "soon-bg"), ("info", "info-bg"), ("ok", "surface"), ("ok", "bg")]


def root_vars(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    block = re.search(r":root\s*\{(.*?)\}", text, re.S)
    return dict(re.findall(r"--([a-z-]+)\s*:\s*(#[0-9a-fA-F]{3,6})\b", block[1] if block else ""))


def luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    channels = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def resolve(palette: dict[str, str], name: str) -> str:
    return name if name.startswith("#") else palette[name]


def failures(palette: dict[str, str], pairs) -> list[str]:
    out = []
    for fg, bg in pairs:
        r = ratio(resolve(palette, fg), resolve(palette, bg))
        if r < MIN:
            out.append(f"{fg} on {bg}: {r:.2f}:1")
    return out


def test_plt_a11y_001_ratio_formula():
    assert ratio("#000000", "#ffffff") == pytest.approx(21.0)
    assert ratio("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)


def test_plt_a11y_001_hearth_contrast():
    palette = {**root_vars(BASE), **root_vars(HEARTH)}
    assert failures(palette, SHARED_PAIRS + HEARTH_PAIRS) == []


@pytest.mark.parametrize("theme", THEMES, ids=lambda p: p.parent.name)
def test_plt_a11y_001_partner_contrast(theme):
    palette = {**root_vars(BASE), **root_vars(theme)}
    assert failures(palette, SHARED_PAIRS + PARTNER_PAIRS) == []


def test_plt_a11y_001_every_built_partner_has_a_theme():
    assert {p.parent.name for p in THEMES} >= {"dental", "larder", "leisure", "outfitters", "paws"}
