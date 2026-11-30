// Booking partner main page (BKG-PAGE-001). Uses only this site's REST routes, so it works
// with the assistant server down (ARC-CHAT-003).
import { explain, formData, get, h, post, showError } from "./dom.js";

const DAY_NAMES = { Mon: "Monday", Tue: "Tuesday", Wed: "Wednesday", Thu: "Thursday", Fri: "Friday",
  Sat: "Saturday", Sun: "Sunday" };
const $ = (id) => document.getElementById(id);
let info = null;
let chosen = null;

function addDays(iso, days) {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function renderPrices() {
  const cats = info.categories;
  const head = h("tr", {}, h("th", { scope: "col" }, "Service"), cats.map((c) => h("th", { scope: "col" }, c.label)));
  const rows = info.services.map((s) => {
    const prices = Object.fromEntries(s.prices.map((p) => [p.category, p.priceLabel]));
    const name = h("th", { scope: "row" }, s.name,
      s.durationMin ? h("span", { class: "muted" }, ` (${s.durationMin} min)`) : null,
      s.notes ? h("span", { class: "service-note" }, s.notes) : null);
    return h("tr", {}, name, cats.map((c) => prices[c.id]
      ? h("td", {}, prices[c.id])
      : h("td", { class: "muted" }, h("span", { "aria-hidden": "true" }, "—"), h("span", { class: "visually-hidden" }, "Not offered"))));
  });
  $("prices").replaceChildren(h("div", { class: "table-wrap" },
    h("table", { class: "prices" }, h("caption", { class: "visually-hidden" }, "Prices by service"),
      h("thead", {}, head), h("tbody", {}, rows))));
  if (info.demoNote) {
    $("demo-note").textContent = info.demoNote;
    $("demo-note").hidden = false;
  }
}

function renderHours() {
  const byDay = Object.fromEntries(info.hours.map((x) => [x.weekday, x]));
  $("hours").replaceChildren(...Object.keys(DAY_NAMES).map((d) => h("tr", {},
    h("th", { scope: "row" }, DAY_NAMES[d]),
    h("td", {}, byDay[d] ? `${byDay[d].open}–${byDay[d].close}` : "Closed"))));
  $("closed").replaceChildren(info.closedDates.length
    ? h("p", {}, h("strong", {}, "Also closed: "), info.closedDates.map((c) => c.dateLabel).join(", "))
    : "");
  $("policies").replaceChildren(...info.policies.map((p) => h("div", { class: "policy" },
    h("h3", {}, p.title), h("p", {}, p.text))));
  $("contact").textContent = `${info.address} · ${info.phone} · ${info.email}`;
}

function currentService() {
  return info.services.find((s) => s.id === $("service").value);
}

function syncService() {
  const service = currentService();
  const labels = Object.fromEntries(info.categories.map((c) => [c.id, c.label]));
  $("category").replaceChildren(...service.prices.map((p) =>
    h("option", { value: p.category }, `${labels[p.category]} (${p.priceLabel})`)));
  const bounded = service.session && (service.session.ageMin !== null || service.session.ageMax !== null);
  $("age-field").hidden = !bounded;
  $("nights-field").hidden = !service.stay;
  if (service.stay && !$("nights").value) $("nights").value = service.stay.minNights;
  resetSlots();
}

function resetSlots() {
  chosen = null;
  $("slot-list").hidden = true;
  $("details-form").hidden = true;
  $("search-status").textContent = "";
}

function slotText(slot) {
  const parts = [slot.dateLabel, `${slot.start}–${slot.end}`];
  if (slot.resourceLabel) parts.push(slot.resourceLabel);
  if (slot.unitLabel) parts.push(`${slot.unitLabel}, ${slot.nights} nights`);
  if (slot.placesLeft !== undefined) parts.push(`${slot.placesLeft} places left`);
  parts.push(slot.priceLabel);
  return parts.join(", ");
}

async function search(event) {
  event.preventDefault();
  resetSlots();
  const data = formData(event.target);
  const body = { serviceId: data.serviceId, category: data.category, fromDate: data.fromDate, toDate: data.toDate, max: 20 };
  if (data.earliest) body.earliest = data.earliest.slice(0, 5);
  if (!$("age-field").hidden && data.age !== "") body.age = Number(data.age);
  if (!$("nights-field").hidden && data.nights !== "") body.nights = Number(data.nights);
  $("search-status").textContent = "Looking for free times…";
  const result = await post("/api/slots", body);
  if (!result.ok) {
    $("search-status").textContent = explain(result);
    return;
  }
  if (!result.slots.length) {
    $("search-status").textContent = "No free times in those dates. Try other dates or another time of day.";
    return;
  }
  $("search-status").textContent = `${result.slots.length} free time${result.slots.length > 1 ? "s" : ""} found.`;
  const list = result.slots.map((slot, i) => {
    const id = `slot-${i}`;
    const input = h("input", { type: "radio", name: "slot", id, value: slot.slotId });
    input.addEventListener("change", () => choose(slot, body));
    return h("div", { class: "slot" }, input, h("label", { for: id }, slotText(slot)));
  });
  $("slots").replaceChildren(...list);
  $("slots-more").hidden = !result.more;
  $("slot-list").hidden = false;
}

function choose(slot, search) {
  chosen = { slot, search };
  $("chosen").textContent = `You picked: ${slotText(slot)}`;
  $("details-form").hidden = false;
  showError($("details-form"), null);
}

async function bookChosen(event) {
  event.preventDefault();
  if (!chosen) return;
  const form = event.target;
  const details = formData(form);
  const body = { slotId: chosen.slot.slotId, serviceId: chosen.search.serviceId, category: chosen.search.category,
    expectedPriceP: chosen.slot.priceP, ...details };
  if (chosen.search.age !== undefined) body.age = chosen.search.age;
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  const result = await post("/api/book", body);
  button.disabled = false;
  if (!result.ok) {
    showError(form, result);
    return;
  }
  form.reset();
  resetSlots();
  const done = $("booked");
  done.replaceChildren(h("h3", {}, "Booked"),
    h("p", {}, result.summary, ". ", result.priceLabel, "."),
    h("p", {}, "Your reference is ", h("strong", { class: "ref" }, result.ref),
      ". Keep it, with your last name, to find or cancel this booking."));
  done.hidden = false;
  done.focus();
}

async function find(event) {
  event.preventDefault();
  const data = formData(event.target);
  const target = $("found");
  const result = await post("/api/lookup", { ref: data.ref, lastName: data.lastName });
  if (!result.ok) {
    target.replaceChildren(h("p", { class: "form-error" }, explain(result)));
    return;
  }
  showBooking(result.booking, data);
}

function showBooking(booking, who) {
  const target = $("found");
  const status = booking.status === "booked" ? "Booked" : "Cancelled";
  const children = [h("p", {}, h("strong", {}, `${booking.ref}: ${status}`)), h("p", {}, `${booking.summary}. ${booking.priceLabel}.`)];
  if (booking.status === "booked") {
    children.push(h("button", { type: "button", class: "button button-danger", onclick: () => askCancel(booking, who) },
      "Cancel this booking"));
  }
  target.replaceChildren(...children);
}

function askCancel(booking, who) {
  const dialog = $("cancel-dialog");
  dialog.querySelector(".cancel-summary").textContent = booking.summary;
  $("cancel-yes").onclick = async () => {
    dialog.close();
    const result = await post("/api/cancel", { ref: who.ref, lastName: who.lastName });
    if (result.ok) showBooking(result.booking, who);
    else $("found").replaceChildren(h("p", { class: "form-error" }, explain(result)));
  };
  dialog.showModal();
}

async function health() {
  const target = $("assistant-status");
  const result = await get("/health");
  const up = result.assistant === "up";
  target.textContent = up ? "Assistant online" : "Assistant offline: you can still book with the form above";
  target.className = `status ${up ? "status-up" : "status-down"}`;
}

async function start() {
  const result = await get("/api/info");
  if (!result.ok) {
    $("load-error").hidden = false;
    return;
  }
  info = result;
  document.querySelectorAll("[data-provider-host]").forEach((n) => { n.textContent = info.providerHost; });
  renderPrices();
  renderHours();
  $("service").replaceChildren(...info.services.map((s) => h("option", { value: s.id }, s.name)));
  $("from").value = info.todayIso;
  $("from").min = info.todayIso;
  $("to").value = addDays(info.todayIso, 6);
  $("to").min = info.todayIso;
  $("from").max = $("to").max = addDays(info.todayIso, info.rules.bookAheadDays);
  syncService();
  $("service").addEventListener("change", syncService);
  $("category").addEventListener("change", resetSlots);
  $("search-form").addEventListener("submit", search);
  $("details-form").addEventListener("submit", bookChosen);
  $("find-form").addEventListener("submit", find);
  $("cancel-no").addEventListener("click", () => $("cancel-dialog").close());
}

start();
health();
