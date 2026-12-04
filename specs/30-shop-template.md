# 30 · Shop template

Status: **ready** (revised 2026-11-28 for the Neuro SAN server build, T-003; implementation notes added 2026-11-29, T-500).
Source: `partners/shop/`. Used by partners whose `kind` includes `shop`.
A site is the template plus `partners/sites/<id>/site.json` (a `shop` section for `booking+shop`), `theme.css` and optional `overrides/`.

Retired IDs: ~~SHP-ACT-004/005~~ (the agent basket on the page), ~~SHP-ACT-006/007~~ (page and bridge `place_order`).

## SHP-DATA: Site data contract

**SHP-DATA-001** (MUST) `site.json` (or its `shop` section) holds:

```jsonc
{
  "id": "larder", "name": "Harrowmere Larder", "tagline": "Local grocer, delivered", "businessKind": "grocer",
  "address": "Fictional address, Harrowmere", "phone": "01632 960102", "email": "orders@larder.example",
  "categories": ["fruit_veg", "bakery", "dairy", "pantry", "meat_fish", "frozen", "household"],
  "products": [{
    "id": "passata_500g", "name": "Passata 500g", "category": "pantry",
    "priceP": 95, "unit": "each", "tags": ["vegan", "vegetarian"],
    "allergens": [], "mayContain": [], "stock": 40,
    "variants": null           // or [{ "id": "age_7_8", "label": "Age 7–8", "stock": 5 }]
  }],
  "delivery": { "feeP": 350, "freeOverP": 4000, "minOrderP": 1500,
                "slots": [{ "weekday": "Mon", "start": "16:00", "end": "18:00", "capacity": 6 }], "aheadDays": 7,
                "sameDayCutoff": "12:00" },
  "options": { "giftWrapP": null },
  "policies": [{ "title": "Substitutions", "text": "…" }],
  "rules": { "maxQtyPerLine": 20, "maxLines": 30 },
  "cannotDo": ["alcohol", "prescriptions", "cash on delivery"],
  "sampleQueries": ["…"]
}
```

- Implementation (T-500), changed from the example above:
  - `categories` are `{id, label}` objects, as in the booking contract, so pages and Hearth's directory can show names.
  - Optional per-product `keywords` (≤ 8 words) help search, e.g. "cheese" for Mature cheddar.
  - Optional top-level `seedBusyRate` (0–0.9, default 0) seeds taken delivery places, as the booking template does.
  - Delivery slots have no closed dates yet.
- The validator is declarative Python in `partners/shop/site.py` (as BKG-DATA-001) and refuses unknown keys. It also checks that tags agree with allergens: vegan means vegetarian with no milk, eggs, fish or shellfish; vegetarian has no fish or shellfish; gluten_free has no gluten and dairy_free no milk, including may-contain.

**SHP-DATA-002** (MUST) Allergens use exactly the UK 14 ids: `celery, gluten, crustaceans, eggs, fish, lupin, milk, molluscs, mustard, tree_nuts, peanuts, sesame, soya, sulphites`.

**SHP-DATA-003** (MUST) Product counts:
- The Larder has ≥ 60 products, enough for a week of family dinners.
- Outfitters has ≥ 40, with size variants.
- Paws has ≥ 20.

Each product's allergens are consistent with its name (tested with a keyword table). All products are fictional own-brand, with no real brand names.

**SHP-DATA-004** (MUST) State lives in `data/partners/<id>.db`, with tables `holds`, `orders` and `stock_reserved`, and a `baskets` table for the page's own basket.
- Implementation (T-501/T-502), changed:
  - Reserved stock and slot places are computed from active holds and placed orders, as the booking store computes claims, so there is no `stock_reserved` table.
  - The page keeps its basket in the browser tab (sessionStorage) and prices it with `POST /api/price`, so there is no `baskets` table. Stock is only reserved by a hold or an order, so a server-side basket added nothing.
  - A `quotes` table holds priced baskets for `basketId` (SHP-ACT-008 note). It has no personal data, and quotes expire after 60 minutes.
  - The holds table is named `shop_holds` (T-703), so a booking+shop site keeps both templates' state in one database.

## SHP-PAGE: Pages

**SHP-PAGE-001** (MUST) The main page has:
- the demo banner;
- a catalogue with search, plus category, dietary and "free from" allergen filters;
- product cards showing the price, allergens in bold, may-contain, stock and a variant picker;
- a basket (quantities, subtotal, delivery fee, total) and a delivery slot picker;
- a checkout form: name, address line, UK-shaped postcode, optional phone, delivery notes ≤ 200, and gift wrap if offered. It leads to a confirmation with the order number;
- "Find my order" (order number and postcode);
- an "Ask <name>" chat panel.

There are no card fields (PLT-DEMO-003).

**SHP-PAGE-002** (MUST) The confirm page, `/confirm?hold=<holdId>`, shows:
- the held lines with allergens in bold;
- subtotal, delivery and total;
- the slot and the time left;
- the checkout form;
- two buttons: "Place order" and "Don't order".

An expired hold shows the expiry message (as BKG-PAGE-003).

## SHP-OPS: Engine (`partners/shop/engine.py`)

**SHP-OPS-001** (MUST) Functions:
- `get_info`;
- `search(terms?, category?, tags?, freeFrom?, max?)`;
- `delivery_slots(fromDate?)`;
- `price_lines(lines, giftWrap?)`;
- `hold_basket(lines, slotId, giftWrap?, expectedTotalP)`;
- `confirm_hold(holdId, details)` and `decline_hold(holdId)`;
- `hold_status(holdId)`;
- the page basket functions `get_basket`, `add_to_basket` and `set_quantities`;
- `place_order` (the page's own checkout);
- `lookup(orderNo, postcode)`.

**SHP-OPS-002** (MUST) Refusal conditions (reason codes, T-501: `unknown_product`, `unknown_variant`, `bad_qty`, `qty_over_limit`, `too_many_lines`, `bad_lines`, `out_of_stock`, `not_enough_stock`, `below_minimum`, `slot_unknown`, `slot_full`, `slot_past`, `slot_out_of_range`, `same_day_closed`, `bad_name`, `bad_address`, `bad_postcode`, `bad_phone`, `notes_too_long`, `bad_total`, `total_changed`, `gift_wrap_not_offered`, `bad_gift_wrap`, `basket_unknown`, `hold_unknown`, `hold_expired`, `hold_used`; search: `bad_terms`, `unknown_category`, `bad_tags`, `unknown_allergen`, `bad_max`, `bad_date`; "Find my order": `not_found`, the same for a wrong postcode and an unknown number):
- unknown product or variant;
- out of stock, or quantity > available (stock minus active holds);
- qty > `maxQtyPerLine`, or lines > `maxLines`;
- below `minOrderP`;
- slot full, unknown or past, including same-day after `sameDayCutoff`;
- postcode shape, or name outside 1–60;
- `expectedTotalP` mismatch;
- hold expired, unknown or used.

**SHP-OPS-003** (MUST) The total is the subtotal, plus the delivery fee (0 when the subtotal ≥ `freeOverP`), plus gift wrap. Order numbers use the format `<PREFIX>-<5 digits>`. Holds reserve stock and slot capacity for 10 minutes (as BKG-OPS-004).
- Implementation (T-501):
  - Delivery slot ids are `<YYYY-MM-DD>.<HHMM>`. Slots run from today for `aheadDays` days; today's slots are offered only before `sameDayCutoff` and before they start.
  - The same product and variant twice in one basket is merged into one line.
  - `hold_status` returns `kind: "order"`, the lines with allergens, the totals and the slot, plus `priceLabel` (the total) and `dateIso` (the delivery date), so Hearth's relay and watcher treat it like a booking hold. It returns no delivery details.
  - Checkout details are a name, an address line (1–100), a UK-shaped postcode (stored normalised, e.g. "ZZ99 9ZZ"), an optional phone and notes. There is no email: "Find my order" uses the order number and postcode.

## SHP-API: Partner gateway REST

**SHP-API-001** (MUST) Routes:
- `GET /api/info` and `POST /api/search`;
- `GET /api/delivery-slots`;
- `POST /api/price` (the page's basket) and `POST /api/order`, for the page's own checkout (T-502: no basket routes, see SHP-DATA-004);
- `GET /api/holds/{holdId}`, `POST /api/holds/{holdId}/confirm` and `POST /api/holds/{holdId}/decline`;
- `POST /api/lookup`;
- `POST /api/chat`.

## SHP-ACT: Coded tools

| ID | Tool | Effect | Args | Returns |
| --- | --- | --- | --- | --- |
| **SHP-ACT-001** | `get_shop_info` | read | none | Categories, delivery fee, free-over threshold, minimum, policies, `pageUrl`, today |
| **SHP-ACT-002** | `search_products` | read | `terms` 1–12 strings ≤ 40, `tags?` enum[], `freeFrom?` allergen enum[], `max?` 1–30 | The best match per term: `{term, productId, name, priceP, priceLabel, unit, tags, allergens, mayContain, inStock, variants?}`, plus the `unmatched` terms |
| **SHP-ACT-003** | `get_delivery_slots` | read | `fromDate?` | The next 7 days: `{slotId, dateIso, dateLabel, start, end, available}` |
| **SHP-ACT-008** | `price_basket` | read | `lines` [{productId, variantId?, qty}] 1–30, `giftWrap?` | `{lines, subtotalP, deliveryP, totalP, labels, refusals}` |
| **SHP-ACT-009** | `hold_basket` | write (expires) | `lines`, `slotId`, `giftWrap?`, `expectedTotalP` | `{ok, holdId, summary, totalLabel, confirmUrl, expiresLabel}` or `{ok:false, reason}` |

- Implementation (T-500):
  - `search_products`: dietary `tags` and the `freeFrom` allergens filter the matches, and `freeFrom` also leaves out products that **may contain** the allergen. The result also has `filteredOut`, the best match a filter removed and why (`because`), so the agent can say "the granola may contain peanuts" and offer the substitute from `results`. With no `terms`, REST `/api/search` lists the catalogue (optional `category` and `query`) for the page.
  - `price_basket` lists refused lines in `refusals` and prices the rest. A basket with no refusals that meets the minimum also gets a `basketId` ("Q" + 6 digits, valid 60 minutes) and `deliverySlots`, the next 4 free slots (`slotId`, `dateLabel`, `start`, `end`). Added 2026-12-04 (T-008): in a live run the shop agent priced a basket but never fetched slots, so the parent had nothing to pick.
  - `hold_basket` takes that `basketId` instead of `lines`. Why: Hearth's partner requests are at most 140 characters (ARC-PARTNER-001), and ten product lines don't fit, but "hold basketId Q482913, slotId 2026-12-01.1600, expectedTotalP 3820" does. `lines` still works. It returns `priceLabel` too (the total).
- AC:
  - REST `/api/search` and `search_products` return the same results;
  - totals match hand-computed values at `freeOverP - 1` and at `freeOverP`;
  - every refusal has a test;
  - no tool schema or result has personal fields.

## SHP-NET: Partner network (template)

**SHP-NET-001** (MUST) There is one LLM agent, `<frontAgent>`, plus the tool agents (template `partners/shop/network.hocon.tmpl`, rendered by `partners/shop/network.py`; limits as BKG-NET). Its instructions:
1. The first sentence names the kinds of goods.
2. The grounding block and the cannot-do list.
3. How to work: "When another site's assistant asks, look up each item, say its price and allergens, flag any item that contains an allergen it named, suggest a substitute, give delivery slots, and hold only the exact lines and slot it names. Return the hold id, summary, total and confirm link exactly as the tool gave them."
4. "You never place an order. A person confirms on this site's page."

- Implementation (T-702): a shop whose products carry no dietary tags or allergens (`sells_food` false: Outfitters, the Paws shop) gets item 3 as "look up each item, say its price and which sizes are in stock, suggest a substitute when a size is sold out, give delivery slots, and hold only the exact lines and slot it names". Its search lines describe sizes, not allergen filters, and its page hides the dietary and free-from filters. With gift wrap offered, the instructions say its price.

**SHP-NET-002** (MUST) Sample queries include one allergen question and one declined request (e.g. "Can I pay cash on delivery?").
