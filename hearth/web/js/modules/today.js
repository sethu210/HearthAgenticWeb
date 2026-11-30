// HUB-UI-001 Today: briefing, kit, medicines, chores, digest, "Brief me".
import { get, post, explain } from "../api.js";
import { h, pounds, section } from "../dom.js";

const SEVERITY = { overdue: "Overdue", soon: "Soon", info: "FYI" };
export const BRIEF_ME = "Give me a short prioritised plan for today and this week.";

export async function render(root, ctx) {
  const view = await get("/api/today");
  if (!view.ok) {
    root.replaceChildren(h("p", { class: "form-error" }, explain(view)));
    return;
  }
  const parts = [];
  parts.push(h("div", { class: "today-head" },
    h("p", { class: "today-date" }, view.today.label),
    h("button", { type: "button", onclick: () => ctx.ask(BRIEF_ME) }, "Brief me")));

  // ARC-REM-001 / T-603: the latest daily digest, hidden until one has been written.
  if (view.digest) {
    const at = new Date(view.digest.at);
    const when = Number.isNaN(at.getTime()) ? "" : at.toLocaleString("en-GB", {
      weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/London" });
    parts.push(section("Morning digest",
      h("ul", { class: "digest" }, view.digest.text.split("\n").filter(Boolean).map((line) => h("li", {}, line))),
      when ? h("p", { class: "muted" }, `Written ${when}`) : null));
  }

  const list = h("ul", { class: "briefing" });
  if (!view.briefing.length) list.append(h("li", { class: "muted" }, "Nothing needs attention. Enjoy your day."));
  for (const item of view.briefing) {
    const actions = [];
    if (item.action?.ask) {
      actions.push(h("button", { type: "button", class: "small secondary", "aria-label": `${item.action.label}: ${item.title}`, onclick: () => ctx.ask(item.action.ask) }, item.action.label));
    } else if (item.action?.op) {
      actions.push(h("button", {
        type: "button", class: "small secondary", "aria-label": `${item.action.label}: ${item.title}`,
        onclick: async () => ctx.after(await post("/api/update", { op: item.action.op, id: item.action.id })),
      }, item.action.label));
    }
    if (item.kind === "checkup" && item.id) {
      actions.push(h("button", {
        type: "button", class: "small secondary", "aria-label": `Mark done: ${item.title}`,
        onclick: async () => ctx.after(await post("/api/update", { op: "checkup_done", id: item.id })),
      }, "Mark done"));
    }
    list.append(h("li", { class: `brief brief-${item.severity}` },
      h("span", { class: `badge badge-${item.severity}` }, SEVERITY[item.severity]),
      h("span", { class: "brief-text" }, item.title, h("small", { class: "muted" }, ` · ${item.dueLabel}`)),
      actions.length ? h("span", { class: "record-actions" }, actions) : null));
  }
  parts.push(section("Briefing", list));

  const kitList = (kits) => (kits.length
    ? h("ul", {}, kits.map((k) => h("li", {}, h("strong", {}, `${k.firstName}: `), k.items.join(", "))))
    : h("p", { class: "muted" }, "No kit needed."));
  parts.push(h("div", { class: "grid-2" },
    section("Kit today", kitList(view.kitToday)),
    section("Kit tomorrow", kitList(view.kitTomorrow))));

  parts.push(section("Medicines today", view.medicines.length
    ? h("ul", {}, view.medicines.map((m) => h("li", {}, `${m.firstName ? `${m.firstName}: ` : ""}${m.label} at ${m.times.join(", ")}`)))
    : h("p", { class: "muted" }, "None today.")));

  const today = view.today.iso;
  const chores = h("div", { class: "chores" });
  for (const child of view.chores) {
    const items = child.items.map((item) => {
      const choreId = `chore-${item.id}`;
      const done = item.doneDates.includes(today);
      const box = h("input", {
        type: "checkbox", id: choreId, checked: done,
        onchange: async () => ctx.after(await post("/api/update", box.checked
          ? { op: "chore_done", id: item.id }
          : { op: "chore_undone", id: item.id, fields: { date: today } })),
      });
      return h("li", {}, h("label", { for: choreId, class: "check" }, box,
        ` ${item.title} (${pounds(item.valueP)} each, done ${item.done} this week)`));
    });
    chores.append(h("div", {}, h("h4", {}, `${child.firstName}: ${child.totalLabel} this week`),
      items.length ? h("ul", { class: "plain" }, items) : h("p", { class: "muted" }, "No chores set.")));
  }
  parts.push(section("Chores", view.chores.length ? chores : h("p", { class: "muted" }, "Add children in Family to track chores.")));
  root.replaceChildren(...parts);
}
