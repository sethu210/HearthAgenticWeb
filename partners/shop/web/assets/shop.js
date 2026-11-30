// Shop main page (SHP-PAGE-001). Uses only this site's REST routes, so it works with the
// assistant server down (ARC-CHAT-003). The basket lives in this browser tab
// (sessionStorage) and is priced by the server; stock is reserved only by an order.
import { allergenLabel, allergenLine, explain, formData, get, h, post, showError } from "./dom.js";

const $ = (id) => document.getElementById(id);
const TAG_LABELS = { vegan: "Vegan", vegetarian: "Vegetarian", gluten_free: "Gluten-free", dairy_free: "Dairy-free" };
let info = null;
let basket = [];      // [{productId, variantId?, qty, name}]
let priced = null;    // the last /api/price answer

function storageKey() {
  return `basket:${location.host}`;
}

function loadBasket() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey()) || "[]");
    if (Array.isArray(saved)) basket = saved.filter((l) => l && typeof l.productId === "string" && l.qty > 0);
  } catch {
    basket = [];
  }
}

function saveBasket() {
  try {
    sessionStorage.setItem(storageKey(), JSON.stringify(basket));
  } catch {
    // Private mode or storage blocked: the basket still works until the tab closes.
  }
}

function checkbox(name, value, text) {
  return h("label", { class: "check" }, h("input", { type: "checkbox", name, value }), text);
}

function stockText(item) {
  if (!item.inStock) return h("p", { class: "stock-out" }, "Out of stock");
  if (item.available <= 5) return h("p", { class: "stock-low" }, `Only ${item.available} left`);
  return h("p", { class: "muted" }, "In stock");
}

function productCard(item) {
  const qty = h("input", { type: "number", min: "1", max: String(info.rules.maxQtyPerLine), value: "1",
    inputmode: "numeric", "aria-label": `Quantity of ${item.name}` });
  let variant = null;
  if (item.variants) {
    variant = h("select", { "aria-label": `Size of ${item.name}` },
      item.variants.map((v) => h("option", { value: v.variantId, disabled: !v.inStock }, `${v.label}${v.inStock ? "" : " (sold out)"}`)));
  }
  // PLT-A11Y-001: each Add and Remove button names its product (visible word first, WCAG 2.5.3).
  const add = h("button", { type: "button", class: "button", disabled: !item.inStock, "aria-label": `Add ${item.name}` }, "Add");
  add.addEventListener("click", () => addToBasket(item, variant?.value, Number(qty.value) || 1));
  const tags = item.tags.map((t) => TAG_LABELS[t]).join(" · ");
  return h("article", { class: "product" },
    h("h3", {}, item.name),
    h("p", { class: "price" }, item.priceLabel, h("span", { class: "muted" }, ` ${item.unit}`)),
    tags ? h("p", { class: "muted" }, tags) : null,
    allergenLine(item, info.food),
    stockText(item),
    h("div", { class: "add-row" }, variant, h("label", {}, "Qty ", qty), add));
}

async function search(event) {
  event?.preventDefault();
  const data = formData($("search-form"));
  const body = {
    tags: [...document.querySelectorAll("#tags input:checked")].map((i) => i.value),
    freeFrom: [...document.querySelectorAll("#free-from input:checked")].map((i) => i.value),
  };
  if (data.terms) body.query = data.terms;
  if (data.category) body.category = data.category;
  $("search-status").textContent = "Loading products…";
  const result = await post("/api/search", body);
  if (!result.ok) {
    $("search-status").textContent = explain(result);
    return;
  }
  $("search-status").textContent = result.count
    ? `${result.count} product${result.count > 1 ? "s" : ""}.`
    : "No products match. Try fewer filters or another word.";
  $("products").replaceChildren(...result.products.map(productCard));
}

function addToBasket(item, variantId, qty) {
  const line = basket.find((l) => l.productId === item.productId && (l.variantId || null) === (variantId || null));
  if (line) line.qty += qty;
  else basket.push({ productId: item.productId, ...(variantId ? { variantId } : {}), qty, name: item.name });
  saveBasket();
  $("basket-status").textContent = `Added ${qty} × ${item.name}.`;
  refreshBasket();
}

function apiLines() {
  return basket.map(({ productId, variantId, qty }) => ({ productId, ...(variantId ? { variantId } : {}), qty }));
}

function giftWrap() {
  return Boolean(info.giftWrap) && $("checkout-form").elements.giftWrap.checked;
}

async function refreshBasket() {
  priced = null;
  if (!basket.length) {
    $("basket").replaceChildren(h("p", { class: "muted" }, "Your basket is empty."));
    $("totals").replaceChildren();
    return;
  }
  const result = await post("/api/price", { lines: apiLines(), giftWrap: giftWrap() });
  if (!result.ok) {
    $("totals").replaceChildren(h("p", { class: "form-error" }, explain(result)));
    return;
  }
  priced = result;
  const problems = Object.fromEntries(result.refusals.map((r) => [r.index, r]));
  const byKey = Object.fromEntries(result.lines.map((l) => [`${l.productId}|${l.variantId || ""}`, l]));
  const rows = basket.map((line, index) => {
    const p = byKey[`${line.productId}|${line.variantId || ""}`];
    const qty = h("input", { type: "number", min: "1", value: String(line.qty), inputmode: "numeric",
      "aria-label": `Quantity of ${line.name}` });
    qty.addEventListener("change", () => {
      line.qty = Math.max(1, Number(qty.value) || 1);
      saveBasket();
      refreshBasket();
    });
    const remove = h("button", { type: "button", class: "button button-quiet", "aria-label": `Remove ${line.name}` }, "Remove");
    remove.addEventListener("click", () => {
      basket.splice(index, 1);
      saveBasket();
      $("basket-status").textContent = `Removed ${line.name}.`;
      refreshBasket();
    });
    const note = problems[index] ? h("span", { class: "form-error service-note" }, explain(problems[index])) : null;
    return h("tr", {},
      h("th", { scope: "row" }, p ? p.name : line.name, p?.variantLabel ? ` (${p.variantLabel})` : "",
        p && info.food ? h("span", { class: "service-note" }, allergenLine(p, info.food)) : null, note),
      h("td", {}, qty), h("td", {}, p ? p.lineLabel : "—"), h("td", {}, remove));
  });
  $("basket").replaceChildren(h("div", { class: "table-wrap" }, h("table", { class: "basket-lines" },
    h("caption", { class: "visually-hidden" }, "Basket"),
    h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Item"), h("th", { scope: "col" }, "Qty"),
      h("th", { scope: "col" }, "Price"), h("th", { scope: "col" }, h("span", { class: "visually-hidden" }, "Remove")))),
    h("tbody", {}, rows))));
  const total = (label, value, cls) => h("tr", { class: cls }, h("th", { scope: "row" }, label), h("td", {}, value));
  const notes = [];
  if (result.belowMinimum) notes.push(h("p", { class: "form-error" }, `The minimum order is ${result.minOrderLabel}.`));
  else if (result.labels.toFreeDelivery) notes.push(h("p", { class: "muted" }, `Spend ${result.labels.toFreeDelivery} more for free delivery.`));
  $("totals").replaceChildren(h("table", { class: "totals" }, h("caption", { class: "visually-hidden" }, "Totals"),
    h("tbody", {}, total("Subtotal", result.labels.subtotal), total("Delivery", result.labels.delivery),
      result.labels.giftWrap ? total("Gift wrap", result.labels.giftWrap) : null,
      total("Total", result.labels.total, "total"))), ...notes);
}

async function loadSlots() {
  const result = await get("/api/delivery-slots");
  if (!result.ok || !result.slots.length) {
    $("slots").replaceChildren(h("p", { class: "muted" }, result.ok ? "No delivery slots are free this week." : explain(result)));
    return;
  }
  $("slots").replaceChildren(...result.slots.map((slot, i) => {
    const id = `dslot-${i}`;
    return h("div", { class: "slot" }, h("input", { type: "radio", name: "slotId", id, value: slot.slotId, form: "checkout-form" }),
      h("label", { for: id }, `${slot.dateLabel}, ${slot.start}–${slot.end} (${slot.available} left)`));
  }));
}

async function checkout(event) {
  event.preventDefault();
  const form = event.target;
  const details = formData(form);
  const chosen = document.querySelector('input[name="slotId"]:checked');
  if (!basket.length || !priced) return showError(form, { reason: "bad_lines" });
  if (priced.refusals.length) return showError(form, priced.refusals[0]);
  if (priced.belowMinimum) return showError(form, { reason: "below_minimum" });
  if (!chosen) return showError(form, { reason: "slot_unknown" });
  delete details.giftWrap;
  delete details.slotId;
  const body = { lines: apiLines(), slotId: chosen.value, giftWrap: giftWrap(), expectedTotalP: priced.totalP, ...details };
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  const result = await post("/api/order", body);
  button.disabled = false;
  if (!result.ok) {
    showError(form, result);
    if (["total_changed", "out_of_stock", "not_enough_stock"].includes(result.reason)) refreshBasket();
    if (["slot_full", "slot_past", "same_day_closed"].includes(result.reason)) loadSlots();
    return;
  }
  form.reset();
  basket = [];
  saveBasket();
  refreshBasket();
  loadSlots();
  const done = $("ordered");
  done.replaceChildren(h("h3", {}, "Order placed"), h("p", {}, `${result.summary}. Total ${result.totalLabel}.`),
    h("p", {}, "Your order number is ", h("strong", { class: "ref" }, result.ref),
      ". Keep it, with your postcode, to find this order."));
  done.hidden = false;
  done.focus();
}

async function find(event) {
  event.preventDefault();
  const data = formData(event.target);
  const result = await post("/api/lookup", { orderNo: data.orderNo, postcode: data.postcode });
  const target = $("found");
  if (!result.ok) {
    target.replaceChildren(h("p", { class: "form-error" }, explain(result)));
    return;
  }
  const order = result.order;
  target.replaceChildren(h("p", {}, h("strong", {}, `${order.ref}: placed`)),
    h("p", {}, `${order.summary}. Total ${order.totalLabel}.`),
    h("ul", {}, order.lines.map((l) => h("li", {}, `${l.qty} × ${l.name}${l.variantLabel ? ` (${l.variantLabel})` : ""}: ${l.lineLabel}`))));
}

async function health() {
  const target = $("assistant-status");
  const result = await get("/health");
  const up = result.assistant === "up";
  target.textContent = up ? "Assistant online" : "Assistant offline: you can still shop with the page above";
  target.className = `status ${up ? "status-up" : "status-down"}`;
}

async function start() {
  const result = await get("/api/info");
  if (!result.ok) {
    $("load-error").hidden = false;
    return;
  }
  info = result.shop ? { ...result.shop, providerHost: result.providerHost } : result;   // Paws: booking info + shop
  document.querySelectorAll("[data-provider-host]").forEach((n) => { n.textContent = info.providerHost; });
  $("category").append(...info.categories.map((c) => h("option", { value: c.id }, c.label)));
  if (info.food) {
    $("tags").append(...info.tags.map((t) => checkbox("tag", t, TAG_LABELS[t] || t)));
    $("free-from").append(...info.allergens.map((a) => checkbox("freeFrom", a.id, allergenLabel(a.id))));
  } else {
    document.querySelector(".filters").hidden = true;      // no dietary or allergen filters for clothes
  }
  const d = info.delivery;
  $("delivery-terms").textContent = `Delivery ${d.feeLabel}, free over ${d.freeOverLabel}. Minimum order ${d.minOrderLabel}. ` +
    `Same-day orders close at ${d.sameDayCutoff}.`;
  if (info.giftWrap) {
    $("gift-field").hidden = false;
    $("gift-price").textContent = `(${info.giftWrap.priceLabel})`;
    $("checkout-form").elements.giftWrap.addEventListener("change", refreshBasket);
  }
  $("policies").replaceChildren(...info.policies.map((p) => h("div", { class: "policy" }, h("h3", {}, p.title), h("p", {}, p.text))));
  $("contact").textContent = `${info.address} · ${info.phone} · ${info.email}`;
  if (info.demoNote) {
    $("demo-note").textContent = info.demoNote;
    $("demo-note").hidden = false;
  }
  $("search-form").addEventListener("submit", search);
  $("checkout-form").addEventListener("submit", checkout);
  $("find-form").addEventListener("submit", find);
  loadBasket();
  search();
  refreshBasket();
  loadSlots();
}

start();
health();
