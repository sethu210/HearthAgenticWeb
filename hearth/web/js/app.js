// Hearth page shell (HUB-ARCH-001): in-page navigation, first run, shared context for modules.
import { explain, get, post } from "./api.js";
import { h, toast } from "./dom.js";
import * as calendar from "./modules/calendar.js";
import * as family from "./modules/family.js";
import * as money from "./modules/money.js";
import * as occasions from "./modules/occasions.js";
import * as privacy from "./modules/privacy.js";
import * as settings from "./modules/settings.js";
import * as today from "./modules/today.js";

const MODULES = { today, calendar, money, family, occasions, privacy, settings };
const SECTIONS = ["today", "calendar", "money", "family", "occasions", "assistant", "privacy", "settings"];

const ctx = {
  state: null,
  info: { providerHost: "unknown" },
  after,
  ask,
  confirm: confirmDialog,
  rerender: () => show(false),
};

async function load() {
  const [state, info] = await Promise.all([get("/api/state"), get("/api/info")]);
  ctx.state = state.ok ? state.state : null;
  if (info.ok) ctx.info = info;
  document.querySelectorAll("[data-provider-host]").forEach((node) => { node.textContent = ctx.info.providerHost; });
}

function route() {
  const name = location.hash.slice(1);
  return SECTIONS.includes(name) ? name : "today";
}

async function show(moveFocus = true) {
  const name = route();
  const firstRun = document.getElementById("first-run");
  const empty = ctx.state === null && name !== "assistant" && name !== "privacy";
  firstRun.hidden = !empty;
  for (const id of SECTIONS) {
    const node = document.getElementById(id);
    node.hidden = empty || id !== name;
  }
  document.querySelectorAll(".nav a").forEach((link) => {
    if (link.getAttribute("href") === `#${name}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  if (empty) return;
  const module = MODULES[name];
  const section = document.getElementById(name);
  if (module) {
    const body = section.querySelector(".module-body");
    if (name === "privacy" && ctx.state === null) ctx.state = { receipt: [] };
    try {
      await module.render(body, ctx);
    } catch (error) {
      console.error(error);
      body.replaceChildren(h("p", { class: "form-error" }, "Something went wrong showing this section."));
    }
  }
  if (moveFocus) section.querySelector("h2")?.focus();
}

async function after(result) {
  if (!result || !result.ok) {
    toast(explain(result || { reason: "unknown" }), { error: true });
    return;
  }
  await load();
  if (result.undoId) {
    const entry = (ctx.state?.undo || []).find((u) => u.id === result.undoId);
    toast(entry ? entry.label : "Saved", { undoId: result.undoId, onUndo: refresh });
  }
  await show(false);
}

async function refresh() {
  await load();
  await show(false);
}

function ask(text) {
  location.hash = "#assistant";
  document.querySelector("[data-chat]")?.dispatchEvent(new CustomEvent("chat:send", { detail: text }));
}

function confirmDialog(message, action) {
  const dialog = document.getElementById("confirm-dialog");
  dialog.querySelector(".confirm-message").textContent = message;
  const yes = dialog.querySelector(".confirm-yes");
  const handler = async () => {
    dialog.close();
    await action();
  };
  yes.onclick = handler;
  dialog.showModal();
}

document.getElementById("first-run-demo").addEventListener("click", async () => after(await post("/api/demo")));
document.getElementById("first-run-empty").addEventListener("click", async () => after(await post("/api/start-empty")));
document.querySelector("#confirm-dialog .confirm-no").addEventListener("click", () => document.getElementById("confirm-dialog").close());
window.addEventListener("hashchange", () => show(true));

// HUB-OPS-003 / T-203: assistant writes come back from the gateway as a "changes" event.
const chatRoot = document.querySelector("[data-chat]");
chatRoot?.addEventListener("chat:changes", async (event) => {
  await refresh();
  for (const item of event.detail) toast(`${item.label} by the assistant`, { undoId: item.undoId, onUndo: refresh });
});
// HUB-PRIV-004: Allow adds the business to Allowed partners, then re-sends the last message.
chatRoot?.addEventListener("chat:allow", async (event) => {
  const { partner, partnerName, lastText } = event.detail;
  const result = await post("/api/partners/allow", { partner, allowed: true });
  if (!result.ok) {
    toast(explain(result), { error: true });
    return;
  }
  toast(`Hearth can now ask ${partnerName}. You can change this in Privacy.`);
  if (lastText) chatRoot.dispatchEvent(new CustomEvent("chat:send", { detail: lastText }));
});

// ARC-HITL-003: while a hold waits for the parent, poll Hearth's own record of it. The
// gateway's watcher asks the business; a confirmed hold is logged in Hearth with Undo.
const seenHolds = new Map();
let holdTimer = null;
async function pollHolds() {
  const result = await get("/api/holds");
  if (!result.ok) return;
  let waiting = false;
  for (const hold of result.holds) {
    const before = seenHolds.get(hold.holdId);
    seenHolds.set(hold.holdId, hold.status);
    if (hold.status === "held") waiting = true;
    if (before === undefined || before === hold.status) continue;
    if (hold.status === "confirmed") {
      await refresh();
      // The undo label says "Booked at" or "Ordered at" (ops.log_booking).
      const entry = (ctx.state?.undo || []).find((u) => u.id === hold.undoId);
      toast(entry ? entry.label : `Confirmed at ${hold.partnerName} (${hold.ref})`,
        hold.undoId ? { undoId: hold.undoId, onUndo: refresh } : {});
    } else if (hold.status === "declined") {
      toast(`Nothing was confirmed at ${hold.partnerName}: the hold was released.`);
    } else if (hold.status === "expired") {
      toast(`The hold at ${hold.partnerName} has expired. Ask again.`);
    }
  }
  clearTimeout(holdTimer);
  if (waiting) holdTimer = setTimeout(pollHolds, 4000);
}
chatRoot?.addEventListener("chat:answer", (event) => {
  if ((event.detail.cards || []).some((c) => c.type === "confirm")) {
    for (const c of event.detail.cards) if (c.type === "confirm" && !seenHolds.has(c.holdId)) seenHolds.set(c.holdId, "held");
    pollHolds();
  }
});

async function health() {
  const target = document.getElementById("assistant-status");
  const result = await get("/health");
  const up = result.assistant === "up";
  target.textContent = up ? "Assistant online" : "Assistant offline: everything else still works";
  target.className = `status ${up ? "status-up" : "status-down"}`;
}

await load();
await show(false);
health();
pollHolds();
