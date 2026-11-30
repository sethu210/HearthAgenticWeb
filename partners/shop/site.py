"""Shop site data: load and validate `partners/sites/<id>/site.json` (SHP-DATA-001..003).

Declarative Python like the booking validator (partners/booking/site.py), sharing its
helpers. It refuses unknown keys. Allergens are exactly the UK 14 (SHP-DATA-002), and
the dietary tags must agree with them (a vegan product contains no milk, for example).
"""

from __future__ import annotations

import json
from typing import Any

from common.config import get_site, load_config, site_origin
from common.dates import WEEKDAYS, is_time, minutes
from partners.booking.site import (DEMO_EMAIL, DRAMA_PHONE, ID, SITES_DIR, SiteError, _id_list, _int,
                                   _is_text, _keys, _text, has_site_data, site_path, with_registry)

__all__ = ["ALLERGENS", "TAGS", "SiteError", "has_site_data", "load_shop_site", "validate_shop", "SITES_DIR"]

ALLERGENS = ("celery", "gluten", "crustaceans", "eggs", "fish", "lupin", "milk", "molluscs", "mustard",
             "tree_nuts", "peanuts", "sesame", "soya", "sulphites")          # SHP-DATA-002, UK 14
TAGS = ("vegan", "vegetarian", "gluten_free", "dairy_free")
ANIMAL = {"milk", "eggs", "fish", "crustaceans", "molluscs"}
NOT_VEGETARIAN = {"fish", "crustaceans", "molluscs"}

TOP_KEYS = {"id", "name", "tagline", "businessKind", "address", "phone", "email", "categories", "products",
            "delivery", "options", "policies", "rules", "cannotDo", "sampleQueries", "seedBusyRate", "demoNote"}
OPTIONAL_TOP = {"demoNote", "seedBusyRate"}
PRODUCT_KEYS = {"id", "name", "category", "priceP", "unit", "tags", "allergens", "mayContain", "stock",
                "variants", "keywords"}
DELIVERY_KEYS = {"feeP", "freeOverP", "minOrderP", "slots", "aheadDays", "sameDayCutoff"}
RULE_KEYS = {"maxQtyPerLine", "maxLines"}


def load_shop_site(site_id: str, config: dict | None = None, sites_dir=None) -> dict[str, Any]:
    """site.json plus `_reg` from config. Raises SiteError listing every problem."""
    path = site_path(site_id, sites_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise SiteError(f"{site_id}: no site.json") from error
    except json.JSONDecodeError as error:
        raise SiteError(f"{site_id}: site.json is not JSON ({error})") from error
    config = config or load_config()
    reg = get_site(config, site_id)
    extra = {}
    if reg["kind"] == "booking+shop":                    # Paws (PTN-5): the shop is a section
        data = shop_view(data)
        extra["shopPath"] = SHOP_PATH
    problems = validate_shop(data)
    if isinstance(data, dict) and data.get("id") != site_id:
        problems.append(f"id must be {site_id!r} (the folder name)")
    if problems:
        raise SiteError(f"{site_id}: " + "; ".join(problems))
    return with_registry(data, reg["refPrefix"], site_origin(config, reg),
                         network=reg["network"], front_agent=reg["frontAgent"], **extra)


SHOP_PATH = "/shop"                                     # a booking+shop site's shop pages
SHARED_KEYS = ("id", "name", "tagline", "businessKind", "address", "phone", "email", "policies", "cannotDo",
               "sampleQueries", "seedBusyRate", "demoNote")


def shop_view(data: Any) -> Any:
    """A booking+shop site.json as a shop: the shared facts plus its `shop` section
    (categories, products, delivery, options, rules)."""
    if not isinstance(data, dict) or not isinstance(data.get("shop"), dict):
        return {"shop": "missing"}                         # fails validation with a clear message
    return {**{k: data[k] for k in SHARED_KEYS if k in data}, **data["shop"]}


def validate_shop(data: Any) -> list[str]:
    if not isinstance(data, dict):
        return ["site.json must be an object"]
    p: list[str] = []
    _keys(p, "site", data, TOP_KEYS, TOP_KEYS - OPTIONAL_TOP)
    for key in ("name", "tagline", "businessKind", "address"):
        _text(p, key, data.get(key), 1, 120)
    if not (isinstance(data.get("phone"), str) and DRAMA_PHONE.match(data["phone"])):
        p.append("phone must be in the Ofcom drama range 01632 960xxx")
    if not (isinstance(data.get("email"), str) and DEMO_EMAIL.match(data["email"])):
        p.append("email must use an example domain")
    if "demoNote" in data:
        _text(p, "demoNote", data["demoNote"], 1, 200)
    rate = data.get("seedBusyRate", 0)
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 0 <= rate <= 0.9:
        p.append("seedBusyRate must be a number from 0 to 0.9")

    categories = _id_list(p, "categories", data.get("categories"), {"id", "label"})
    if not categories:
        p.append("categories must not be empty")
    rules = data.get("rules")
    if not isinstance(rules, dict):
        p.append("rules must be an object")
        rules = {}
    else:
        _keys(p, "rules", rules, RULE_KEYS, RULE_KEYS)
        _int(p, "rules.maxQtyPerLine", rules.get("maxQtyPerLine"), 1, 99)
        _int(p, "rules.maxLines", rules.get("maxLines"), 1, 50)

    products = data.get("products")
    if not isinstance(products, list) or not products:
        p.append("products must be a non-empty list")
        products = []
    seen: set[str] = set()
    for index, product in enumerate(products):
        _product(p, index, product, categories, seen)

    _delivery(p, data.get("delivery"))
    options = data.get("options")
    if not isinstance(options, dict) or set(options) != {"giftWrapP"}:
        p.append("options must be {giftWrapP}")
    elif options["giftWrapP"] is not None:
        _int(p, "options.giftWrapP", options["giftWrapP"], 0, 10_000)

    policies = data.get("policies")
    if not isinstance(policies, list):
        p.append("policies must be a list")
    else:
        for index, policy in enumerate(policies):
            if not isinstance(policy, dict):
                p.append(f"policies[{index}] must be an object")
                continue
            _keys(p, f"policies[{index}]", policy, {"title", "text"}, {"title", "text"})
            _text(p, f"policies[{index}].title", policy.get("title"), 1, 60)
            _text(p, f"policies[{index}].text", policy.get("text"), 1, 400)
    cannot = data.get("cannotDo")
    if not isinstance(cannot, list) or not cannot or not all(_is_text(c, 1, 80) for c in cannot):
        p.append("cannotDo must be a non-empty list of short strings")
    queries = data.get("sampleQueries")
    if not isinstance(queries, list) or not 4 <= len(queries) <= 6 or not all(_is_text(q, 1, 200) for q in queries):
        p.append("sampleQueries must be 4-6 strings, the last one a query the site declines (SHP-NET-002)")
    return p


def _product(p, index, product, categories, seen) -> None:
    label = f"products[{index}]"
    if not isinstance(product, dict):
        p.append(f"{label} must be an object")
        return
    _keys(p, label, product, PRODUCT_KEYS, PRODUCT_KEYS - {"keywords"})
    pid = product.get("id")
    if not (isinstance(pid, str) and ID.match(pid)):
        p.append(f"{label}.id must match {ID.pattern}")
    elif pid in seen:
        p.append(f"{label}: duplicate id {pid}")
    else:
        seen.add(pid)
        label = f"product {pid}"
    _text(p, f"{label}.name", product.get("name"), 1, 60)
    if product.get("category") not in categories:
        p.append(f"{label}.category must be one of the categories")
    _int(p, f"{label}.priceP", product.get("priceP"), 1, 100_000)
    _text(p, f"{label}.unit", product.get("unit"), 1, 20)
    _int(p, f"{label}.stock", product.get("stock"), 0, 1000)
    tags = _enum_list(p, f"{label}.tags", product.get("tags"), TAGS)
    allergens = _enum_list(p, f"{label}.allergens", product.get("allergens"), ALLERGENS)
    may = _enum_list(p, f"{label}.mayContain", product.get("mayContain"), ALLERGENS)
    if allergens & may:
        p.append(f"{label}: an allergen can't be in both allergens and mayContain")
    if "vegan" in tags and (allergens & ANIMAL or "vegetarian" not in tags):
        p.append(f"{label}: vegan products are also vegetarian and contain no milk, eggs, fish or shellfish")
    if "vegetarian" in tags and allergens & NOT_VEGETARIAN:
        p.append(f"{label}: vegetarian products contain no fish or shellfish")
    if "gluten_free" in tags and "gluten" in allergens | may:
        p.append(f"{label}: gluten_free products contain no gluten")
    if "dairy_free" in tags and "milk" in allergens | may:
        p.append(f"{label}: dairy_free products contain no milk")
    words = product.get("keywords", [])
    if not isinstance(words, list) or len(words) > 8 or not all(_is_text(w, 1, 30) for w in words):
        p.append(f"{label}.keywords must be at most 8 short words")
    variants = product.get("variants")
    if variants is not None:
        if not isinstance(variants, list) or not variants:
            p.append(f"{label}.variants must be null or a non-empty list")
            return
        ids: set[str] = set()
        for i, variant in enumerate(variants):
            where = f"{label}.variants[{i}]"
            if not isinstance(variant, dict) or set(variant) != {"id", "label", "stock"}:
                p.append(f"{where} must have exactly ['id', 'label', 'stock']")
                continue
            if not (isinstance(variant["id"], str) and ID.match(variant["id"])) or variant["id"] in ids:
                p.append(f"{where}.id must be a unique id")
            ids.add(variant["id"])
            _text(p, f"{where}.label", variant["label"], 1, 40)
            _int(p, f"{where}.stock", variant["stock"], 0, 1000)


def _enum_list(p, label, value, allowed) -> set[str]:
    if not isinstance(value, list) or not set(value) <= set(allowed) or len(set(value)) != len(value):
        p.append(f"{label} must be distinct values from {list(allowed)}")
        return set()
    return set(value)


def _delivery(p, delivery) -> None:
    if not isinstance(delivery, dict):
        p.append("delivery must be an object")
        return
    _keys(p, "delivery", delivery, DELIVERY_KEYS, DELIVERY_KEYS)
    for key in ("feeP", "freeOverP", "minOrderP"):
        _int(p, f"delivery.{key}", delivery.get(key), 0, 1_000_000)
    _int(p, "delivery.aheadDays", delivery.get("aheadDays"), 1, 14)
    if not is_time(delivery.get("sameDayCutoff")):
        p.append("delivery.sameDayCutoff must be HH:MM")
    slots = delivery.get("slots")
    if not isinstance(slots, list) or not slots:
        p.append("delivery.slots must be a non-empty list")
        return
    seen = set()
    for i, slot in enumerate(slots):
        if not (isinstance(slot, dict) and set(slot) == {"weekday", "start", "end", "capacity"}
                and slot["weekday"] in WEEKDAYS and is_time(slot["start"]) and is_time(slot["end"])
                and minutes(slot["start"]) < minutes(slot["end"])):
            p.append(f"delivery.slots[{i}] must be {{weekday, start, end, capacity}} with start < end")
            continue
        _int(p, f"delivery.slots[{i}].capacity", slot["capacity"], 1, 100)
        key = (slot["weekday"], slot["start"])
        if key in seen:
            p.append(f"delivery.slots[{i}]: {slot['weekday']} {slot['start']} listed twice")
        seen.add(key)
