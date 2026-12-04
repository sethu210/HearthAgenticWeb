"""Render a shop site's network and coded-tool shim (ARC-REPO-001, SHP-NET, PLT-ACT-004).

Used by scripts/build.py. Enums (tags, allergens) are fixed; limits come from site.json.
"""

from __future__ import annotations

import json
from pathlib import Path

from common.dates import money_label

from partners.shop.engine import sells_food
from partners.shop.site import ALLERGENS, TAGS

TEMPLATE = Path(__file__).resolve().parent / "network.hocon.tmpl"
TOOL_CLASSES = ("GetShopInfo", "SearchProducts", "GetDeliverySlots", "PriceBasket", "HoldBasket")


def _lines_param(site: dict) -> dict:
    line = {"type": "object", "properties": {
        "productId": {"type": "string", "maxLength": 40, "description": "The productId from search_products."},
        "qty": {"type": "integer", "minimum": 1, "maximum": site["rules"]["maxQtyPerLine"],
                "description": "How many."},
    }, "required": ["productId", "qty"]}
    if any(p["variants"] for p in site["products"]):
        line["properties"]["variantId"] = {"type": "string", "maxLength": 40,
                                           "description": "The variantId (size) for products with variants."}
    return {"type": "array", "items": line, "minItems": 1, "maxItems": site["rules"]["maxLines"],
            "description": "The basket lines."}


def _gift(site: dict) -> dict:
    if site["options"]["giftWrapP"] is None:
        return {}
    return {"giftWrap": {"type": "boolean", "description": "Optional: gift wrap the order."}}


def search_params() -> dict:
    return {"type": "object", "properties": {
        "terms": {"type": "array", "items": {"type": "string", "maxLength": 40}, "minItems": 1, "maxItems": 12,
                  "description": "Items to look up, one per term, e.g. [\"penne\", \"passata\"]."},
        "tags": {"type": "array", "items": {"type": "string", "enum": list(TAGS)},
                 "description": "Optional: only products with all these dietary tags."},
        "freeFrom": {"type": "array", "items": {"type": "string", "enum": list(ALLERGENS)},
                     "description": "Optional: leave out products that contain or may contain these allergens."},
        "max": {"type": "integer", "minimum": 1, "maximum": 30, "description": "Optional: at most this many terms."},
    }, "required": ["terms"]}


def price_params(site: dict) -> dict:
    return {"type": "object", "properties": {"lines": _lines_param(site), **_gift(site)}, "required": ["lines"]}


def hold_params(site: dict) -> dict:
    lines = _lines_param(site)
    lines["description"] = "Optional, instead of basketId: the exact lines."
    return {"type": "object", "properties": {
        "basketId": {"type": "string", "maxLength": 10, "description": "The basketId from price_basket."},
        "lines": lines,
        "slotId": {"type": "string", "maxLength": 20, "description": "The exact slotId from get_delivery_slots."},
        **_gift(site),
        "expectedTotalP": {"type": "integer", "minimum": 0, "maximum": 10000000,
                           "description": "The basket's totalP from price_basket, in pence."},
    }, "required": ["slotId", "expectedTotalP"]}


def _names(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def values(site: dict, llm: dict) -> dict[str, str]:
    reg = site["_reg"]
    goods = _names([c["label"].lower() for c in site["categories"]])
    first = f"You are the assistant for {site['name']}, a fictional {site['businessKind']} in Harrowmere, selling {goods}."
    text_values = {"@FIRST_SENTENCE@": first, "@CANNOT_DO@": "; ".join(site["cannotDo"])}
    for key, value in text_values.items():
        if '"""' in value:
            raise ValueError(f"{site['id']}: site text must not contain triple quotes")
    description = f"{site['name']}, a fictional {site['businessKind']} in Harrowmere: {goods}."
    variants = any(p["variants"] for p in site["products"])
    if sells_food(site):                                      # SHP-NET-001 item 3, food shops
        when = ("When another site's assistant asks, look up each item, say its price and allergens, flag any item "
                "that contains an allergen it named, suggest a substitute, give delivery slots, and hold only the "
                "exact lines and slot it names.")
        search = ("- search_products takes up to 12 terms and returns the best match for each. Pass dietary needs as "
                  "tags (vegan, vegetarian, gluten_free, dairy_free) and allergies as freeFrom (" + ", ".join(ALLERGENS)
                  + "). filteredOut lists the best match a filter removed and why: say \"<name> contains "
                  "<allergen>\" and offer the match from results as the substitute. Say which terms were unmatched.\n"
                  "- For an allergy, treat \"may contain\" as unsafe too.")
        fact = "allergens"
    else:                                                     # clothing, gifts (T-702)
        when = ("When another site's assistant asks, look up each item, say its price and which sizes are in stock, "
                "suggest a substitute when a size is sold out, give delivery slots, and hold only the exact lines "
                "and slot it names.")
        search = ("- search_products takes up to 12 terms and returns the best match for each, with its variants "
                  "(sizes): variantId, label and whether each is in stock. Say which terms were unmatched.")
        fact = "size and whether it is in stock"
    if site["options"]["giftWrapP"] is not None:
        search += ("\n- Gift wrap costs " + money_label(site["options"]["giftWrapP"]) + " per order: pass giftWrap "
                   "true to price_basket when asked; the basketId keeps it.")
    return {
        "@WHEN_ASKED@": when, "@SEARCH_LINES@": search, "@ITEM_FACT@": fact,
        "@VARIANT_HINT@": "; for a product with sizes, also the variantId" if variants else "",
        **text_values,
        "@NETWORK_DESCRIPTION@": json.dumps(description, ensure_ascii=False),
        "@FRONT_DESCRIPTION@": json.dumps(
            f"The assistant for {site['name']}: products, prices, allergens, basket totals and delivery slots. "
            "It can hold a basket for 10 minutes; a person orders on the site. Send the question as the request.",
            ensure_ascii=False),
        "@SITE_ID_JSON@": json.dumps(site["id"]),
        "@FRONT_AGENT_JSON@": json.dumps(reg["frontAgent"]),
        "@SAMPLE_QUERIES@": json.dumps(site["sampleQueries"], ensure_ascii=False),
        "@LLM_CONFIG@": json.dumps(llm),
        "@SEARCH_PARAMS@": json.dumps(search_params()),
        "@PRICE_PARAMS@": json.dumps(price_params(site)),
        "@HOLD_PARAMS@": json.dumps(hold_params(site)),
    }


def render_network(site: dict, llm: dict) -> str:
    text = TEMPLATE.read_text(encoding="utf-8")
    for key, value in values(site, llm).items():
        text = text.replace(key, value)
    return "# Generated by scripts/build.py from partners/shop/network.hocon.tmpl. Do not edit.\n" + text


def shim_source(site_id: str) -> str:
    """A per-site module binding the generic tool classes to one site (ARC-REPO-001)."""
    lines = [f'"""Generated by scripts/build.py for site {site_id}. Do not edit."""', "",
             "from partners.shop.coded_tools import shop_tools as _base", ""]
    for name in TOOL_CLASSES:
        lines += ["", f"class {name}(_base.{name}):", f"    site_id = {site_id!r}", ""]
    return "\n".join(lines)


def shims(site_id: str) -> dict[str, str]:
    """coded_tools/<network>/ files for one site."""
    return {"shop_tools.py": shim_source(site_id)}
