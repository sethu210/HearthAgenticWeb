// DOM helpers and generic editors. Text goes in with textContent only (never innerHTML).
import { explain, post } from "./api.js";

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const UK14 = ["celery", "gluten", "crustaceans", "eggs", "fish", "lupin", "milk", "molluscs",
  "mustard", "tree_nuts", "peanuts", "sesame", "soya", "sulphites"];

let uid = 0;
export const nextId = (prefix = "f") => `${prefix}-${++uid}`;

export function h(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && typeof value !== "string") node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export const pretty = (text) => (text ? String(text).replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : "");

export function pounds(pence) {
  if (pence === null || pence === undefined) return "";
  const sign = pence < 0 ? "-" : "";
  const abs = Math.abs(pence);
  return `${sign}£${Math.floor(abs / 100).toLocaleString("en-GB")}.${String(abs % 100).padStart(2, "0")}`;
}

export function toPence(text) {
  const clean = String(text).replace(/[£,\s]/g, "");
  if (!clean) return null;
  if (!/^-?\d+(\.\d{1,2})?$/.test(clean)) return NaN;
  return Math.round(parseFloat(clean) * 100);
}

export function dateLabel(iso) {
  if (!iso) return "";
  const d = new Date(`${iso}T12:00:00`);
  return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" })
    .replace(/,/g, "");
}

// ---------------------------------------------------------------- toast (HUB-OPS-003)

export function toast(message, { undoId, onUndo, error = false } = {}) {
  const region = document.getElementById("toasts");
  const item = h("div", { class: `toast${error ? " toast-error" : ""}`, role: error ? "alert" : "status" },
    h("span", {}, message));
  if (undoId) {
    item.append(" · ", h("button", {
      type: "button", class: "link-button", onclick: async () => {
        const result = await post("/api/undo", { undoId });
        item.remove();
        if (result.ok) toast(`Undone: ${result.label}`);
        else toast(explain(result), { error: true });
        onUndo?.();
      },
    }, "Undo"));
  }
  item.append(h("button", { type: "button", class: "toast-close", "aria-label": "Dismiss", onclick: () => item.remove() }, "×"));
  region.append(item);
  // PLT-A11Y-001 / WCAG 2.2.1: a toast with Undo stays until dismissed (the toast is the only
  // way to undo). A plain toast goes after 5 s, but not while focus is inside it.
  if (undoId) return;
  const expire = () => { if (item.contains(document.activeElement)) setTimeout(expire, 2000); else item.remove(); };
  setTimeout(expire, 5000);
}

// ---------------------------------------------------------------- field inputs

function memberOptions(ctx, emptyLabel = "Whole family") {
  return [["", emptyLabel], ...(ctx.state.members || []).map((m) => [m.id, m.firstName])];
}

function select(id, options, value) {
  const node = h("select", { id });
  for (const [v, label] of options) node.append(h("option", { value: v, selected: String(value ?? "") === String(v) }, label));
  return node;
}

// Each field: {key, label, type, options?, required?, max?, fields? (obj/rows), hint?}
export function fieldInput(field, value, ctx) {
  const id = nextId(field.key);
  let control;
  let read;
  switch (field.type) {
    case "money":
      control = h("input", { id, inputmode: "decimal", value: value === null || value === undefined ? "" : (value / 100).toFixed(2), placeholder: "0.00" });
      read = () => toPence(control.value);
      break;
    case "number":
      control = h("input", { id, type: "number", step: "1", min: field.min ?? 0, max: field.maxValue, value: value ?? "" });
      read = () => (control.value === "" ? null : Number(control.value));
      break;
    case "date": case "time": case "month":
      control = h("input", { id, type: field.type, value: value ?? "" });
      read = () => control.value || null;
      break;
    case "select": case "weekday": case "member": {
      const options = field.type === "weekday" ? WEEKDAYS.map((d) => [d, d])
        : field.type === "member" ? memberOptions(ctx, field.emptyLabel)
          : [...(field.required ? [] : [["", "—"]]), ...field.options.map((o) => (Array.isArray(o) ? o : [o, pretty(o)]))];
      control = select(id, options, value);
      read = () => control.value || null;
      break;
    }
    case "checkbox":
      control = h("input", { id, type: "checkbox", checked: Boolean(value) });
      read = () => control.checked;
      break;
    case "tags":
      control = h("input", { id, value: (value || []).join(", "), placeholder: field.placeholder || "comma, separated" });
      read = () => control.value.split(",").map((s) => s.trim()).filter(Boolean);
      break;
    case "multi": {
      const chosen = new Set(value || []);
      const boxes = field.options.map((o) => {
        const boxId = nextId(o);
        const box = h("input", { id: boxId, type: "checkbox", value: o, checked: chosen.has(o) });
        return { box, node: h("label", { class: "check", for: boxId }, box, ` ${pretty(o)}`) };
      });
      const group = h("fieldset", { class: "multi" }, h("legend", {}, field.label), boxes.map((b) => b.node));
      return { node: group, read: () => boxes.filter((b) => b.box.checked).map((b) => b.box.value), key: field.key };
    }
    case "obj": {
      const parts = field.fields.map((f) => fieldInput(f, (value || {})[f.key], ctx));
      const group = h("fieldset", { class: "group" }, h("legend", {}, field.label), parts.map((p) => p.node));
      return {
        node: group, key: field.key, read: () => {
          const out = {};
          for (const p of parts) { const v = p.read(); if (v !== null && v !== "") out[p.key] = v; }
          return Object.keys(out).length ? out : null;
        },
      };
    }
    case "rows":
      return rowsInput(field, value, ctx);
    default:
      control = h("input", { id, value: value ?? "", maxlength: field.max || 80 });
      read = () => (control.value.trim() ? control.value.trim() : null);
  }
  if (field.required) control.required = true;
  const node = h("div", { class: `field field-${field.type || "text"}` },
    h("label", { for: id }, field.label), control, field.hint ? h("small", { class: "muted" }, field.hint) : null);
  return { node, read, key: field.key, control };
}

function rowsInput(field, value, ctx) {
  const list = h("div", { class: "rows" });
  const rows = [];
  const addRow = (row) => {
    const parts = field.fields.map((f) => fieldInput(f, (row || {})[f.key], ctx));
    const entry = { parts };
    const remove = h("button", { type: "button", class: "small secondary", onclick: () => { rows.splice(rows.indexOf(entry), 1); entry.node.remove(); } }, "Remove");
    entry.node = h("div", { class: "row" }, parts.map((p) => p.node), remove);
    // PLT-A11Y-001: name the row the button removes (visible word first), and keep it current.
    const first = entry.node.querySelector("input,select,textarea");
    const label = () => {
      const v = first?.tagName === "SELECT" ? first.selectedOptions[0]?.textContent : first?.value;
      remove.setAttribute("aria-label", `Remove ${field.itemLabel || "row"}${v && v.trim() ? `: ${v.trim()}` : ""}`);
    };
    entry.node.addEventListener("input", label);
    label();
    rows.push(entry);
    list.append(entry.node);
  };
  (value || []).forEach(addRow);
  const node = h("fieldset", { class: "group" }, h("legend", {}, field.label), list,
    h("button", { type: "button", class: "small secondary", onclick: () => addRow({}) }, `Add ${field.itemLabel || "row"}`));
  return {
    node, key: field.key, read: () => rows.map((r) => {
      const out = {};
      for (const p of r.parts) { const v = p.read(); if (v !== null && v !== "") out[p.key] = v; }
      return out;
    }).filter((r) => Object.keys(r).length),
  };
}

function readForm(parts, base) {
  const record = { ...base };
  for (const part of parts) {
    const v = part.read();
    if (typeof v === "number" && Number.isNaN(v)) return { error: `Check ${part.key}: use an amount like 12.50.` };
    record[part.key] = v;
  }
  return { record };
}

function showError(target, result) {
  target.textContent = explain(result);
}

// ---------------------------------------------------------------- record editor (list sections)

export function recordEditor(ctx, { section, title, fields, summary, filter, intro, addLabel }) {
  const records = (ctx.state[section] || []).filter(filter || (() => true));
  const box = h("section", { class: "card", "aria-label": title });
  const formSlot = h("div");
  const list = h("ul", { class: "records" });
  const headingId = nextId("h");
  box.append(h("h3", { id: headingId }, title));
  box.setAttribute("aria-labelledby", headingId);
  if (intro) box.append(h("p", { class: "muted" }, intro));
  if (!records.length) list.append(h("li", { class: "muted" }, "Nothing here yet."));
  for (const record of records) {
    list.append(h("li", { class: "record" },
      h("span", { class: "record-text" }, summary(record, ctx)),
      h("span", { class: "record-actions" },
        h("button", { type: "button", class: "small secondary", "aria-label": `Edit ${summary(record, ctx)}`, onclick: () => openForm(record) }, "Edit"),
        h("button", {
          type: "button", class: "small danger", "aria-label": `Delete ${summary(record, ctx)}`,
          onclick: async () => ctx.after(await post(`/api/records/${section}/delete`, { id: record.id })),
        }, "Delete"))));
  }
  const add = h("button", { type: "button", onclick: () => openForm(null) }, addLabel || "Add");
  box.append(list, add, formSlot);

  function openForm(record) {
    formSlot.replaceChildren();
    const parts = fields.map((f) => fieldInput(f, record ? record[f.key] : f.default, ctx));
    const error = h("p", { class: "form-error", role: "alert" });
    const form = h("form", { class: "editor" },
      h("h4", {}, record ? `Edit ${title.toLowerCase()}` : `Add to ${title.toLowerCase()}`),
      parts.map((p) => p.node), error,
      h("div", { class: "buttons" },
        h("button", { type: "submit" }, "Save"),
        h("button", { type: "button", class: "secondary", onclick: () => formSlot.replaceChildren() }, "Cancel")));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const { record: data, error: problem } = readForm(parts, record ? { ...record } : {});
      if (problem) { error.textContent = problem; return; }
      const result = await post(`/api/records/${section}`, { record: data });
      if (!result.ok) { showError(error, result); return; }
      ctx.after(result);
    });
    formSlot.append(form);
    parts[0]?.node.querySelector("input,select,textarea")?.focus();
  }
  return box;
}

// ---------------------------------------------------------------- value editor (whole-list settings)

export function valueEditor(ctx, { name, title, fields, value, intro, itemLabel, map }) {
  const box = h("section", { class: "card" });
  const headingId = nextId("h");
  box.setAttribute("aria-labelledby", headingId);
  box.append(h("h3", { id: headingId }, title));
  if (intro) box.append(h("p", { class: "muted" }, intro));
  const rows = rowsInput({ key: name, label: title, fields, itemLabel }, value, ctx);
  rows.node.querySelector("legend").classList.add("visually-hidden");
  const error = h("p", { class: "form-error", role: "alert" });
  const form = h("form", { class: "editor" }, rows.node, error, h("button", { type: "submit", "aria-label": `Save ${title.toLowerCase()}` }, "Save"));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const result = await post(`/api/value/${name}`, { value: map ? map(rows.read()) : rows.read() });
    if (!result.ok) { showError(error, result); return; }
    ctx.after(result);
  });
  box.append(form);
  return box;
}

export function memberName(ctx, id) {
  return (ctx.state.members || []).find((m) => m.id === id)?.firstName || "";
}

export function section(title, ...children) {
  const headingId = nextId("h");
  return h("section", { class: "card", "aria-labelledby": headingId }, h("h3", { id: headingId }, title), ...children);
}
