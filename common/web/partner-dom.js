// Shared helpers for partner pages (booking and shop templates). Text goes in with
// textContent only (never innerHTML).

export function h(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

async function parse(response) {
  try {
    return await response.json();
  } catch {
    return { ok: false, reason: `http_${response.status}` };
  }
}

export async function get(path) {
  try {
    return await parse(await fetch(path, { headers: { Accept: "application/json" } }));
  } catch {
    return { ok: false, reason: "gateway_unreachable" };
  }
}

export async function post(path, body = {}) {
  try {
    return await parse(await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }));
  } catch {
    return { ok: false, reason: "gateway_unreachable" };
  }
}

const COMMON_REASONS = {
  gateway_unreachable: "We couldn't reach the site. Check your connection and try again.",
  bad_origin: "Please use this site's own page.",
};

// A site template's refusal reasons in plain words.
export function explainer(reasons) {
  const all = { ...COMMON_REASONS, ...reasons };
  return (result) => all[result?.reason] || "Something went wrong. Please try again.";
}

export function formData(form) {
  const data = {};
  for (const [key, value] of new FormData(form).entries()) data[key] = String(value).trim();
  return data;
}

export function errorShower(explain) {
  return (form, result) => {
    const target = form.querySelector("[data-error]");
    if (target) target.textContent = result ? explain(result) : "";
    for (const input of form.querySelectorAll("[aria-invalid]")) input.removeAttribute("aria-invalid");
    const field = result?.field && form.querySelector(`[name="${result.field}"]`);
    if (field) {
      field.setAttribute("aria-invalid", "true");
      field.focus();
    }
  };
}
