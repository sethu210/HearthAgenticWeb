// Shop confirm page (SHP-PAGE-002, ARC-HITL-002): the only place a held basket becomes an
// order, behind a person's click. The hold id comes from the link; the delivery details
// never go to an agent.
import { allergenLine, explain, formData, get, h, post, showError } from "./dom.js";

const $ = (id) => document.getElementById(id);
const holdId = new URLSearchParams(location.search).get("hold") || "";
const EXPIRED = "This hold has expired. Ask again for a new basket.";
let timer = null;
let food = true;
let deadline = 0;

// The outcome replaces the form. After a click it takes focus, so a screen reader reads it
// (PLT-A11Y-001).
function message(text, extra = []) {
  clearInterval(timer);
  $("confirm-form").hidden = true;
  const notice = h("div", { class: "notice", tabindex: "-1" }, h("p", {}, text), ...extra);
  $("hold-view").replaceChildren(notice);
  return notice;
}

function left() {
  const seconds = Math.max(0, Math.round((deadline - Date.now()) / 1000));
  return { seconds, text: `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}` };
}

function showHold(hold) {
  deadline = Date.now() + hold.secondsLeft * 1000;
  const countdown = h("p", { class: "countdown", "aria-live": "off" }, "");
  const announce = h("p", { class: "visually-hidden", "aria-live": "polite" }, "");
  const rows = hold.lines.map((l) => h("tr", {},
    h("th", { scope: "row" }, `${l.name}${l.variantLabel ? ` (${l.variantLabel})` : ""}`,
      food ? h("span", { class: "service-note" }, allergenLine(l, food)) : null),
    h("td", {}, String(l.qty)), h("td", {}, l.lineLabel)));
  const total = (label, value, cls) => value ? h("tr", { class: cls }, h("th", { scope: "row" }, label), h("td", {}, value)) : null;
  $("hold-view").replaceChildren(
    h("div", { class: "table-wrap" }, h("table", { class: "basket-lines" },
      h("caption", { class: "visually-hidden" }, "Held items"),
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Item"), h("th", { scope: "col" }, "Qty"), h("th", { scope: "col" }, "Price"))),
      h("tbody", {}, rows))),
    h("table", { class: "totals" }, h("caption", { class: "visually-hidden" }, "Totals"),
      h("tbody", {}, total("Subtotal", hold.labels.subtotal), total("Delivery", hold.labels.delivery),
        total("Gift wrap", hold.labels.giftWrap), total("Total", hold.labels.total, "total"))),
    h("p", {}, h("strong", {}, "Delivery: "), `${hold.dateLabel}, ${hold.start}–${hold.end}`),
    countdown, announce);
  const tick = () => {
    const t = left();
    countdown.textContent = `Held for you for another ${t.text}.`;
    if (t.seconds === 60) announce.textContent = "One minute left to confirm.";
    if (t.seconds === 0) message(EXPIRED);
  };
  tick();
  timer = setInterval(tick, 1000);
  $("confirm-form").hidden = false;
}

async function load() {
  const [hold, about] = await Promise.all([get(`/api/holds/${encodeURIComponent(holdId)}`), get("/api/info")]);
  if (about.ok) food = (about.shop || about).food !== false;
  if (!hold.ok || hold.status === "expired") return message(EXPIRED);
  if (hold.status === "confirmed") return message(`This basket is already ordered. Your order number is ${hold.ref}.`);
  if (hold.status === "declined") return message("You chose not to order this basket. It has been released.");
  showHold(hold);
}

async function confirm(event) {
  event.preventDefault();
  const form = event.target;
  const buttons = form.querySelectorAll("button");
  buttons.forEach((b) => { b.disabled = true; });
  const result = await post(`/api/holds/${encodeURIComponent(holdId)}/confirm`, formData(form));
  buttons.forEach((b) => { b.disabled = false; });
  if (!result.ok) {
    if (["hold_expired", "hold_unknown", "hold_used"].includes(result.reason)) return message(explain(result));
    showError(form, result);
    return;
  }
  form.reset();
  message("Order placed.", [
    h("p", {}, `${result.summary}. Total ${result.totalLabel}.`),
    h("p", {}, "Your order number is ", h("strong", { class: "ref" }, result.ref),
      ". You can close this tab: the assistant that found this basket will see that it's ordered."),
  ]).focus();
}

async function decline() {
  const result = await post(`/api/holds/${encodeURIComponent(holdId)}/decline`, {});
  message(result.ok ? "Not ordered. The basket has been released." : explain(result)).focus();
}

$("confirm-form").addEventListener("submit", confirm);
$("decline-button").addEventListener("click", decline);
load();
