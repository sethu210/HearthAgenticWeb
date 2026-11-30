// HUB-UI-002 Calendar: 14-day agenda with clash markers, events, clubs, terms, bins, .ics.
import { get, explain } from "../api.js";
import { h, memberName, pretty, recordEditor, section, valueEditor } from "../dom.js";

const EVENT_KINDS = ["school", "kit", "payment", "appointment", "childcare", "club", "birthday", "other"];
let startIso = null;     // remembered while the page is open

function addDays(iso, days) {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

export async function render(root, ctx) {
  const query = startIso ? `?start=${startIso}&days=14` : "";
  const view = await get(`/api/agenda${query}`);
  if (!view.ok) {
    root.replaceChildren(h("p", { class: "form-error" }, explain(view)));
    return;
  }
  const first = view.days[0].dateIso;
  const clashesByDay = {};
  for (const clash of view.clashes) (clashesByDay[clash.dateIso] ||= []).push(clash);

  const nav = h("div", { class: "buttons" },
    h("button", { type: "button", class: "secondary", onclick: () => { startIso = addDays(first, -14); ctx.rerender(); } }, "Previous 14 days"),
    h("button", { type: "button", class: "secondary", onclick: () => { startIso = null; ctx.rerender(); } }, "Today"),
    h("button", { type: "button", class: "secondary", onclick: () => { startIso = addDays(first, 14); ctx.rerender(); } }, "Next 14 days"),
    h("a", { class: "button", href: "/api/calendar.ics", download: "hearth-reminders.ics" }, "Export reminders (.ics)"));

  const days = h("ol", { class: "agenda" });
  for (const day of view.days) {
    const clashes = clashesByDay[day.dateIso] || [];
    const entries = day.entries.map((e) => {
      const who = e.memberId ? `${memberName(ctx, e.memberId)}: ` : "";
      const time = e.start ? `${e.start}${e.end ? `–${e.end}` : ""} ` : "";
      return h("li", { class: `entry entry-${e.kind}` }, h("span", { class: "entry-kind" }, pretty(e.kind)), ` ${time}${who}${e.title}`);
    });
    const marks = clashes.map((c) => h("li", { class: "entry clash" },
      h("span", { class: "badge badge-overdue" }, "Clash"),
      c.kind === "pickup"
        ? ` ${c.start}–${c.end} ${memberName(ctx, c.memberId)}: ${c.items[0]}, and every adult is busy`
        : ` ${c.start}–${c.end} ${memberName(ctx, c.memberId)}: ${c.items.join(" overlaps ")}`));
    days.append(h("li", { class: "agenda-day" },
      h("h4", {}, day.dateLabel),
      entries.length || marks.length ? h("ul", { class: "plain" }, marks, entries) : h("p", { class: "muted" }, "Nothing planned.")));
  }

  const state = ctx.state;
  root.replaceChildren(
    section("Next 14 days", nav, days),
    recordEditor(ctx, {
      section: "events", title: "Events", addLabel: "Add event",
      summary: (e) => `${e.date}${e.start ? ` ${e.start}` : ""} · ${e.title}${e.memberId ? ` (${memberName(ctx, e.memberId)})` : ""}${e.recurring ? " · weekly" : ""}`,
      fields: [
        { key: "title", label: "Title", required: true, max: 80 },
        { key: "date", label: "Date", type: "date", required: true },
        { key: "start", label: "Start", type: "time" },
        { key: "end", label: "End", type: "time" },
        { key: "memberId", label: "Who", type: "member" },
        { key: "kind", label: "Kind", type: "select", options: EVENT_KINDS },
        { key: "recurring", label: "Repeats", type: "select", options: [["weekly", "Every week"]] },
        { key: "amountP", label: "Amount to pay (£)", type: "money" },
      ],
    }),
    recordEditor(ctx, {
      section: "tasks", title: "Tasks", addLabel: "Add task",
      summary: (t) => `${t.status === "done" ? "✓ " : ""}${t.due || "no date"} · ${t.title}`,
      fields: [
        { key: "title", label: "Title", required: true, max: 80 },
        { key: "due", label: "Due", type: "date" },
        { key: "memberId", label: "Who", type: "member" },
        { key: "status", label: "Status", type: "select", required: true, options: ["open", "done"], default: "open" },
        { key: "amountP", label: "Amount to pay (£)", type: "money" },
      ],
    }),
    recordEditor(ctx, {
      section: "clubs", title: "Clubs and activities", addLabel: "Add club",
      summary: (k) => `${k.weekday} ${k.start}–${k.end} · ${k.title} (${memberName(ctx, k.memberId)})`,
      fields: [
        { key: "title", label: "Club", required: true, max: 60 },
        { key: "memberId", label: "Who", type: "member", required: true, emptyLabel: "Choose" },
        { key: "weekday", label: "Day", type: "weekday", required: true },
        { key: "start", label: "Start", type: "time", required: true },
        { key: "end", label: "End", type: "time", required: true },
        { key: "kit", label: "Kit to pack", max: 40 },
      ],
    }),
    valueEditor(ctx, {
      name: "schoolTerms", title: "School closures", value: state.schoolTerms, itemLabel: "closure",
      intro: "INSET days use Date. Half terms and holidays use From and To.",
      fields: [
        { key: "kind", label: "Kind", type: "select", required: true, options: ["inset", "half_term", "holiday"] },
        { key: "date", label: "Date", type: "date" },
        { key: "from", label: "From", type: "date" },
        { key: "to", label: "To", type: "date" },
      ],
    }),
    valueEditor(ctx, {
      name: "bins", title: "Bin collections", value: state.bins, itemLabel: "bin",
      intro: "Anchor is any date the bin was (or will be) collected.",
      fields: [
        { key: "kind", label: "Bin", required: true, max: 30 },
        { key: "weekday", label: "Day", type: "weekday", required: true },
        { key: "everyWeeks", label: "Every (weeks)", type: "number", required: true, min: 1, maxValue: 8 },
        { key: "anchor", label: "Anchor date", type: "date", required: true },
      ],
    }),
    valueEditor(ctx, {
      name: "availability", title: "When an adult is free for appointments", value: state.availability,
      itemLabel: "time", intro: "Used to filter appointment slots that partners offer.",
      fields: [
        { key: "weekday", label: "Day", type: "weekday", required: true },
        { key: "from", label: "From", type: "time", required: true },
        { key: "to", label: "To", type: "time", required: true },
      ],
    }),
  );
}
