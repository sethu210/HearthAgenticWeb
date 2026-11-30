"""SHP-DATA-001..003, PTN-2: the Larder's site.json and the shop validator.

The allergen consistency test uses a keyword table: a product whose name says "cheese"
must list milk, unless the name says it's dairy-free, and so on.
"""

import copy
import json
import re

import pytest

from partners.shop.site import ALLERGENS, SITES_DIR, load_shop_site, validate_shop

LARDER = load_shop_site("larder")
PRODUCTS = LARDER["products"]

# allergen -> (name keywords that mean it is contained, name phrases that are exceptions)
CONTAINS = {
    "gluten": (["bread", "loaf", "wrap", "pitta", "naan", "crumpet", "bun", "pasta", "penne", "spaghetti",
                "lasagne", "noodle", "flour", "oat", "pizza", "granola", "cornflake", "fish finger", "sausage",
                "burger", "soy sauce"], ["gluten-free", "rice noodle"]),
    "milk": (["milk", "cheese", "cheddar", "mozzarella", "halloumi", "paneer", "yoghurt", "butter", "cream", "naan",
              "pizza", "korma"], ["dairy-free", "coconut milk", "peanut butter"]),
    "eggs": (["egg", "lasagne", "ice cream"], []),
    "peanuts": (["peanut"], []),
    "fish": (["tuna", "salmon", "cod", "haddock", "fish"], []),
    "crustaceans": (["prawn"], []),
    "soya": (["soy", "soya", "tofu"], []),
    "sesame": (["houmous", "hummus", "seeded", "sesame", "tahini"], []),
    "celery": (["stock cube"], []),
}
MEAT = ["chicken", "beef", "pork", "mince", "bacon", "ham", "lamb", "tuna", "salmon", "cod", "haddock", "prawn", "fish"]
REAL_BRANDS = ["tesco", "sainsbury", "asda", "heinz", "warburtons", "hovis", "kellogg", "cathedral city", "lurpak",
               "philadelphia", "quorn", "birds eye", "dolmio", "uncle ben", "napolina", "alpro", "oatly", "flora",
               "fairy", "andrex", "persil", "lenor", "patak", "sharwood", "kingsmill", "mcvitie", "nestle", "muller"]


def has_word(name: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word)}(e?s)?\b", name, re.I) is not None


def test_shp_data_003_enough_products_for_a_week_of_dinners():
    assert len(PRODUCTS) >= 60
    food = [p for p in PRODUCTS if p["category"] != "household"]
    for tag in ("vegetarian", "vegan", "gluten_free", "dairy_free"):
        assert len([p for p in food if tag in p["tags"]]) >= 15, tag
    assert {p["category"] for p in PRODUCTS} == {c["id"] for c in LARDER["categories"]}


@pytest.mark.parametrize("product", PRODUCTS, ids=[p["id"] for p in PRODUCTS])
def test_shp_data_003_allergens_match_the_name(product):
    name = product["name"]
    listed = set(product["allergens"])
    for allergen, (words, exceptions) in CONTAINS.items():
        if any(has_word(name, w) for w in words) and not any(e in name.lower() for e in exceptions):
            assert allergen in listed, f"{name} should list {allergen}"
    if any(has_word(name, w) for w in MEAT):
        assert not {"vegetarian", "vegan"} & set(product["tags"]), f"{name} is not vegetarian"
    if "gluten-free" in name.lower():
        assert "gluten_free" in product["tags"] and "gluten" not in listed
    if "dairy-free" in name.lower():
        assert "dairy_free" in product["tags"] and "milk" not in listed


def test_shp_data_003_no_real_brands():
    text = json.dumps(LARDER).lower()
    assert [b for b in REAL_BRANDS if b in text] == []


def test_shp_data_002_uk_14_allergens():
    assert len(ALLERGENS) == 14
    used = {a for p in PRODUCTS for a in p["allergens"] + p["mayContain"]}
    assert used <= set(ALLERGENS)


def test_ptn_2_larder_delivery_and_cannot_do():
    d = LARDER["delivery"]
    assert (d["feeP"], d["freeOverP"], d["minOrderP"], d["sameDayCutoff"]) == (350, 4000, 1500, "12:00")
    assert {(s["weekday"], s["start"], s["end"], s["capacity"]) for s in d["slots"]} == {
        (w, s, e, 6) for w in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat") for s, e in (("16:00", "18:00"), ("18:00", "20:00"))}
    assert LARDER["cannotDo"] == ["alcohol", "prescriptions", "cash on delivery", "same-day orders after 12:00"]
    assert LARDER["sampleQueries"][-1] == "Can I pay cash on delivery?"                  # SHP-NET-002 (declined)
    assert any("peanut" in q for q in LARDER["sampleQueries"])                         # an allergen question


def raw():
    return json.loads((SITES_DIR / "larder" / "site.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("change, problem", [
    (lambda d: d.update(extra=1), "unknown key extra"),
    (lambda d: d["products"][0].update(allergens=["nuts"]), "allergens must be distinct values"),
    (lambda d: d["products"][0].update(allergens=["milk"]), "vegan products"),              # bananas are vegan
    (lambda d: d["products"][0].update(tags=["gluten_free"], allergens=["gluten"]), "gluten_free products"),
    (lambda d: d["products"][0].update(tags=[], allergens=["milk"], mayContain=["milk"]), "both allergens and mayContain"),
    (lambda d: d["products"][1].update(id=d["products"][0]["id"]), "duplicate id"),
    (lambda d: d["products"][0].update(category="toys"), "category must be one of"),
    (lambda d: d["products"][0].update(priceP=0), "priceP must be"),
    (lambda d: d.update(phone="020 7946 0000"), "drama range"),
    (lambda d: d["delivery"].update(sameDayCutoff="noon"), "sameDayCutoff"),
    (lambda d: d["delivery"]["slots"].append(dict(d["delivery"]["slots"][0])), "listed twice"),
    (lambda d: d["options"].update(giftWrapP="free"), "giftWrapP"),
    (lambda d: d["products"][0].update(variants=[{"id": "a", "label": "A"}]), "variants[0] must have"),
])
def test_shp_data_001_validator_refuses(change, problem):
    data = copy.deepcopy(raw())
    change(data)
    assert any(problem in p for p in validate_shop(data)), validate_shop(data)


def test_shp_data_001_larder_is_valid():
    assert validate_shop(raw()) == []
