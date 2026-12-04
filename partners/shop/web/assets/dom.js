// Shop page helpers: the shared partner helpers plus SHP-OPS-002 reasons in plain words.
import { errorShower, explainer, formData, get, h, post } from "/common/partner-dom.js";

export { formData, get, h, post };

const REASONS = {
  bad_terms: "Search for up to 40 characters.",
  unknown_category: "Pick a category from the list.",
  bad_tags: "Pick a dietary filter from the list.",
  unknown_allergen: "Pick an allergen from the list.",
  bad_lines: "Your basket is empty.",
  unknown_product: "One item isn't sold any more. Remove it and try again.",
  unknown_variant: "Pick a size for this item.",
  bad_qty: "Enter a quantity of 1 or more.",
  qty_over_limit: "That's more than we can sell of one item in one order.",
  too_many_lines: "That's too many different items for one order.",
  out_of_stock: "Sorry, one item has just sold out. Remove it and try again.",
  not_enough_stock: "We don't have that many of one item. Lower the quantity and try again.",
  below_minimum: "Your basket is below our minimum order.",
  slot_unknown: "Pick a delivery slot.",
  slot_full: "Sorry, that delivery slot has just filled up. Pick another.",
  slot_past: "That delivery slot has passed. Pick another.",
  slot_out_of_range: "That slot is too far ahead. Pick another.",
  same_day_closed: "Same-day delivery closes at noon. Pick a later day.",
  bad_total: "Something went wrong with the total. Please refresh the basket.",
  total_changed: "Prices have changed. Check your basket total and try again.",
  gift_wrap_not_offered: "We don't offer gift wrap.",
  bad_gift_wrap: "Something went wrong with gift wrap. Please try again.",
  bad_name: "Enter your full name (up to 60 characters).",
  bad_address: "Enter the first line of your address (up to 100 characters).",
  bad_postcode: "Enter a UK postcode, like ZZ99 9ZZ.",
  bad_phone: "Enter a phone number with 10 to 13 digits, or leave it blank.",
  notes_too_long: "Delivery notes can be up to 200 characters.",
  hold_expired: "This hold has expired. Ask again for a new basket.",
  hold_unknown: "This hold has expired. Ask again for a new basket.",
  hold_used: "This hold has already been used.",
  not_found: "We couldn't find an order with that number and postcode.",
};

export const explain = explainer(REASONS);
export const showError = errorShower(explain);

export const allergenLabel = (id) => id.replace("_", " ");

// "Contains: milk, gluten" with the allergens in bold (SHP-PAGE-001/002). Shops that sell
// no food (info.food false, e.g. clothing) show no allergen line.
export function allergenLine(item, food = true) {
  if (!food) return null;
  const parts = [];
  if (item.allergens?.length) {
    parts.push("Contains: ", ...item.allergens.flatMap((a, i) => [i ? ", " : "", h("strong", {}, allergenLabel(a))]));
  }
  if (item.mayContain?.length) {
    if (parts.length) parts.push(". ");
    parts.push(`May contain: ${item.mayContain.map(allergenLabel).join(", ")}`);
  }
  if (!parts.length) parts.push("No listed allergens");
  return h("p", { class: "allergens" }, ...parts);
}
