"""PLT-A11Y-001 (T-802): regression guards for the accessibility fixes found in the browser pass.
The pass itself (keyboard, labels, names, contrast on the rendered pages) is recorded in
specs/90-tasks.md; these checks read the front-end sources, so they need no browser."""

import re

from common.config import REPO_ROOT

WEB = {
    "base_css": REPO_ROOT / "common" / "web" / "base.css",
    "shop_js": REPO_ROOT / "partners" / "shop" / "web" / "assets" / "shop.js",
    "hearth_dom": REPO_ROOT / "hearth" / "web" / "js" / "dom.js",
}
CONFIRM = [REPO_ROOT / "partners" / kind / "web" for kind in ("booking", "shop")]


def read(path) -> str:
    return path.read_text(encoding="utf-8")


def test_plt_a11y_001_hidden_beats_display_rules():
    # .grid-form { display: grid } used to show a form after `hidden` was set.
    assert re.search(r"\[hidden\]\s*\{\s*display:\s*none\s*!important", read(WEB["base_css"]))


def test_plt_a11y_001_chat_messages_wrap_long_tokens():
    rule = re.search(r"\.chat-msg\s*\{([^}]*)\}", read(WEB["base_css"]))[1]
    assert "overflow-wrap: anywhere" in rule


def test_plt_a11y_001_shop_buttons_name_their_product():
    js = read(WEB["shop_js"])
    assert '"aria-label": `Add ${item.name}`' in js
    assert '"aria-label": `Remove ${line.name}`' in js


def test_plt_a11y_001_confirm_outcome_takes_focus():
    for web in CONFIRM:
        js, html = read(web / "assets" / "confirm.js"), read(web / "confirm.html")
        assert 'id="result"' not in html and '$("result")' not in js, web    # the old, always-empty target
        assert 'class: "notice", tabindex: "-1"' in js, web
        assert js.count(").focus();") >= 2, web                                # after Book and after Don't book


def test_plt_a11y_001_undo_toast_is_not_timed():
    js = read(WEB["hearth_dom"])
    body = js[js.index("export function toast"):]
    body = body[:body.index("\n}\n")]
    assert "if (undoId) return;" in body
    assert body.index("if (undoId) return;") < body.index("setTimeout")
