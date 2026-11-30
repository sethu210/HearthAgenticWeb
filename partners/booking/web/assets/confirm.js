// Confirm page (BKG-PAGE-003, ARC-HITL-002): the only place a held time becomes a booking,
// behind a person's click. The hold id comes from the link; details never go to an agent.
import { explain, formData, get, h, post, showError } from "./dom.js";

const $ = (id) => document.getElementById(id);
const holdId = new URLSearchParams(location.search).get("hold") || "";
const EXPIRED = "This hold has expired. Ask again for a new time.";
let timer = null;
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

function row(label, value) {
  return value ? h("div", { class: "row" }, h("dt", {}, label), h("dd", {}, value)) : null;
}

function showHold(hold) {
  deadline = Date.now() + hold.secondsLeft * 1000;
  const countdown = h("p", { class: "countdown", "aria-live": "off" }, "");
  const announce = h("p", { class: "visually-hidden", "aria-live": "polite" }, "");
  const when = hold.nights
    ? `${hold.dateLabel} for ${hold.nights} nights (check-in ${hold.start}, check-out ${hold.endDateLabel} ${hold.end})`
    : `${hold.dateLabel}, ${hold.start}–${hold.end}`;
  $("hold-view").replaceChildren(
    h("dl", { class: "hold" },
      row("Service", hold.serviceName),
      row("When", when),
      row("With", hold.resourceLabel),
      row("Place", hold.unitLabel),
      row("Sessions", hold.sessions ? `${hold.sessions} weekly, last on ${hold.lastDateIso}` : null),
      row("Price", hold.priceLabel)),
    countdown, announce, policies());
  const tick = () => {
    const t = left();
    countdown.textContent = `Held for you for another ${t.text}.`;
    if (t.seconds === 60) announce.textContent = "One minute left to confirm.";
    if (t.seconds === 0) message(EXPIRED);
  };
  tick();
  timer = setInterval(tick, 1000);
  $("confirm-form").hidden = false;
  if (hold.nights) $("book-button").textContent = "Book this stay";
  else if (!hold.resourceLabel) $("book-button").textContent = "Book this place";
}

let info = null;
function policies() {
  if (!info?.policies?.length) return "";
  return h("details", { class: "policies" }, h("summary", {}, "Policies"),
    ...info.policies.map((p) => h("p", {}, h("strong", {}, `${p.title}: `), p.text)));
}

async function load() {
  const [hold, about] = await Promise.all([get(`/api/holds/${encodeURIComponent(holdId)}`), get("/api/info")]);
  if (about.ok) info = about;
  if (!hold.ok || hold.status === "expired") return message(EXPIRED);
  if (hold.status === "confirmed") return message(`This time is already booked. Your reference is ${hold.ref}.`);
  if (hold.status === "declined") return message("You chose not to book this time. It has been released.");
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
  message("Booked.", [
    h("p", {}, `${result.summary}. ${result.priceLabel}.`),
    h("p", {}, "Your reference is ", h("strong", { class: "ref" }, result.ref),
      ". You can close this tab: the assistant that found this time will see that it's booked."),
  ]).focus();
}

async function decline() {
  const result = await post(`/api/holds/${encodeURIComponent(holdId)}/decline`, {});
  message(result.ok ? "Not booked. The time has been released." : explain(result)).focus();
}

$("confirm-form").addEventListener("submit", confirm);
$("decline-button").addEventListener("click", decline);
load();
