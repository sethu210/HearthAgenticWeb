// HUB-UI-003 Money: CSV import with preview, weekly spend, subscriptions, bills, renewals, meters.
import { get, post, explain } from "../api.js";
import { fieldInput, h, nextId, pounds, pretty, recordEditor, section, toast } from "../dom.js";

const MAX_FILE = 2 * 1024 * 1024;

function table(headers, rows, caption) {
  return h("div", { class: "table-wrap" }, h("table", {},
    caption ? h("caption", { class: "visually-hidden" }, caption) : null,
    h("thead", {}, h("tr", {}, headers.map((x) => h("th", { scope: "col" }, x)))),
    h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c) => h("td", {}, c)))))));
}

function categorySelect(ctx, view, desc, current, label) {
  const id = nextId("cat");
  const node = h("select", {
    id, onchange: async () => ctx.after(await post("/api/money/override", { desc, category: node.value })),
  }, view.categories.map((c) => h("option", { value: c, selected: c === current }, pretty(c))));
  return h("span", {}, h("label", { for: id, class: "visually-hidden" }, label), node);
}

function csvImport(ctx) {
  const textId = nextId("csv");
  const fileId = nextId("file");
  const text = h("textarea", { id: textId, rows: 5, placeholder: "Date,Description,Amount\n20/11/2026,NETFLIX.COM,-12.99" });
  const file = h("input", { id: fileId, type: "file", accept: ".csv,text/csv,text/plain" });
  const status = h("p", { class: "form-error", role: "alert" });
  const preview = h("div");
  file.addEventListener("change", async () => {
    const chosen = file.files[0];
    if (!chosen) return;
    if (chosen.size > MAX_FILE) { status.textContent = "That file is over 2 MB."; return; }
    text.value = await chosen.text();
  });
  const run = async (event) => {
    event.preventDefault();
    status.textContent = "";
    const result = await post("/api/money/csv/preview", { text: text.value });
    if (!result.ok) { status.textContent = explain(result); preview.replaceChildren(); return; }
    const shown = result.transactions.slice(-15).reverse();
    preview.replaceChildren(
      h("p", {}, `${result.transactions.length} transactions found: ${result.new} new, ${result.duplicates} already saved` +
        `${result.skipped ? `, ${result.skipped} rows skipped` : ""}. Only the date, description and amount are kept.`),
      table(["Date", "Description", "Amount", "Category"], shown.map((t) => [t.date, t.desc, pounds(t.amountP), pretty(t.category)]),
        "Preview of imported transactions"),
      h("div", { class: "buttons" },
        h("button", {
          type: "button", disabled: !result.new, onclick: async () => {
            const saved = await post("/api/money/transactions", { transactions: result.transactions });
            if (saved.ok) { toast(`Saved ${saved.added} transactions`); text.value = ""; }
            ctx.after(saved);
          },
        }, `Save ${result.new} new`),
        h("button", { type: "button", class: "secondary", onclick: () => preview.replaceChildren() }, "Cancel")));
  };
  return section("Import a bank statement (CSV)",
    h("p", { class: "muted" }, "Export a CSV from your bank and paste it or choose the file. It's read here and the file itself isn't stored."),
    h("form", { class: "editor", onsubmit: run },
      h("div", { class: "field" }, h("label", { for: textId }, "Paste CSV"), text),
      h("div", { class: "field" }, h("label", { for: fileId }, "Or choose a file"), file),
      status, h("button", { type: "submit" }, "Preview")),
    preview);
}

function budgetsForm(ctx, view) {
  const keys = [["weeklySpendP", "Total weekly spend"], ["weeklyGroceriesP", "Groceries"],
    ["weeklyEatingOutP", "Eating out"], ["weeklyTransportP", "Transport"], ["weeklyOtherP", "Other"]];
  const parts = keys.map(([key, label]) => fieldInput({ key, label: `${label} (£)`, type: "money" }, view.budgets[key], ctx));
  const error = h("p", { class: "form-error", role: "alert" });
  const form = h("form", { class: "editor inline" }, parts.map((p) => p.node), error, h("button", { type: "submit" }, "Save budgets"));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const value = {};
    for (const p of parts) {
      const v = p.read();
      if (Number.isNaN(v)) { error.textContent = "Use amounts like 90.00."; return; }
      if (v !== null) value[p.key] = v;
    }
    const result = await post("/api/value/budgets", { value });
    if (!result.ok) { error.textContent = explain(result); return; }
    ctx.after(result);
  });
  return form;
}

function meterForm(ctx) {
  const parts = [
    fieldInput({ key: "kind", label: "Meter", type: "select", required: true, options: ["electricity", "gas", "water"] }, "electricity", ctx),
    fieldInput({ key: "date", label: "Date", type: "date", required: true }, new Date().toISOString().slice(0, 10), ctx),
    fieldInput({ key: "reading", label: "Reading", type: "number", required: true }, null, ctx),
  ];
  const error = h("p", { class: "form-error", role: "alert" });
  const form = h("form", { class: "editor inline" }, parts.map((p) => p.node), error, h("button", { type: "submit" }, "Add reading"));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const reading = Object.fromEntries(parts.map((p) => [p.key, p.read()]));
    const result = await post("/api/money/meter", { reading });
    if (!result.ok) { error.textContent = explain(result); return; }
    ctx.after(result);
  });
  return form;
}

export async function render(root, ctx) {
  const view = await get("/api/money");
  if (!view.ok) {
    root.replaceChildren(h("p", { class: "form-error" }, explain(view)));
    return;
  }
  const week = view.weekly;
  const spendRows = week.categories.map((c) => {
    const meter = c.budgetP ? h("meter", { min: 0, max: c.budgetP, value: Math.min(c.spentP, c.budgetP), "aria-label": `${pretty(c.category)} spend against budget` }) : "";
    return [pretty(c.category), c.spentLabel, c.budgetLabel || "—", meter, c.over ? h("strong", { class: "warn" }, "Over budget") : ""];
  });
  const weekly = section(`This week (from ${week.weekStartLabel})`,
    h("p", { class: "big" }, `Spent ${week.totalLabel}${week.budgetLabel ? ` of ${week.budgetLabel}` : ""}`,
      week.over ? h("strong", { class: "warn" }, " · over budget") : null),
    spendRows.length ? table(["Category", "Spent", "Budget", "", ""], spendRows, "Spend by category") : h("p", { class: "muted" }, "No spending this week yet."),
    h("h4", {}, "Weekly budgets"), budgetsForm(ctx, view));

  const subs = section("Regular payments",
    view.recurring.length
      ? table(["Payee", "How often", "Last", "Before", "Flags", "Category"], view.recurring.map((r) => [
        r.payee, r.cadence, `${r.lastLabel} on ${r.lastDateLabel}`, r.prevLabel,
        [r.priceRise ? h("span", { class: "badge badge-overdue" }, "Price rise") : null,
          r.duplicates.length ? h("span", { class: "badge badge-soon" }, `Similar to ${r.duplicates.join(", ")}`) : null],
        categorySelect(ctx, view, r.payee, r.category, `Category for ${r.payee}`)]), "Regular payments")
      : h("p", { class: "muted" }, "Import a statement to find regular payments."));

  const bills = section("Bills in the next 45 days", view.bills.length
    ? h("ul", { class: "plain" }, view.bills.map((b) => h("li", {}, `${b.dueLabel} · ${b.payee} · about ${b.expectedLabel}`)))
    : h("p", { class: "muted" }, "None expected."));

  const radar = section("Renewal radar (next 45 days)", view.renewals.length
    ? h("ul", { class: "plain" }, view.renewals.map((r) => h("li", { class: "radar" },
      h("strong", {}, `${pretty(r.kind)}${r.provider ? ` (${r.provider})` : ""}: ends ${r.endLabel}, ${r.daysLeft} days left`),
      r.annualLabel ? h("p", {}, `${r.annualLabel} this year${r.lastYearLabel ? ` vs ${r.lastYearLabel} last year (${r.changeP >= 0 ? "+" : ""}${r.changePct}%)` : ""}`) : null,
      h("ul", {}, r.checklist.map((c) => h("li", {}, c))))))
    : h("p", { class: "muted" }, "Nothing renews in the next 45 days."));

  const meterRows = [];
  for (const [kind, periods] of Object.entries(view.meters)) {
    for (const p of periods) {
      meterRows.push([pretty(kind), `${p.fromIso} to ${p.toIso}`, `${p.perDay} a day`,
        p.risePct === null ? "—" : `${p.risePct > 0 ? "+" : ""}${p.risePct}%`,
        p.flag ? h("strong", { class: "warn" }, "Up more than 25%") : ""]);
    }
  }
  const metersBox = section("Meter readings",
    meterRows.length ? table(["Meter", "Period", "Usage", "Change", ""], meterRows, "Meter usage") : h("p", { class: "muted" }, "Add two readings to see a trend."),
    meterForm(ctx));

  const recent = section("Recent transactions",
    view.recent.length
      ? table(["Date", "Description", "Amount", "Category"], view.recent.map((t) => [t.date, t.desc, pounds(t.amountP),
        categorySelect(ctx, view, t.desc, t.category, `Category for ${t.desc} on ${t.date}`)]), "Recent transactions")
      : h("p", { class: "muted" }, "No transactions saved."),
    view.recent.length ? h("button", {
      type: "button", class: "danger small",
      onclick: async () => ctx.confirm("Delete all saved transactions?", async () => ctx.after(await post("/api/money/transactions/clear"))),
    }, "Delete saved transactions") : null);

  root.replaceChildren(weekly, csvImport(ctx), subs, bills, radar,
    recordEditor(ctx, {
      section: "renewals", title: "Renewals", addLabel: "Add renewal",
      summary: (r) => `${pretty(r.kind)} · ends ${r.endDate}${r.annualP ? ` · ${pounds(r.annualP)}` : ""}`,
      fields: [
        { key: "kind", label: "What", required: true, max: 40, hint: "e.g. car_insurance, broadband" },
        { key: "provider", label: "Provider", max: 60 },
        { key: "endDate", label: "Ends", type: "date", required: true },
        { key: "annualP", label: "This year (£)", type: "money" },
        { key: "lastYearP", label: "Last year (£)", type: "money" },
      ],
    }),
    metersBox, recent);
}
