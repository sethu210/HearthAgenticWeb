// REST client for the Hearth gateway (HUB-OPS). Same origin only.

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

const REASONS = {
  required: "This field is required.",
  bad_date: "Use a valid date.",
  bad_time: "Use a time like 15:30.",
  bad_month: "Use a month like 2027-06.",
  too_long: "That's too long.",
  out_of_range: "That number is out of range.",
  not_integer: "Use a whole number.",
  bad_choice: "Pick one of the options.",
  end_before_start: "The end must be after the start.",
  unknown_field: "That field isn't allowed.",
  changed_since: "That has changed since, so it can't be undone.",
  unknown_undo: "Nothing to undo.",
  columns_not_detected: "Couldn't find date, description and amount columns in that file.",
  no_rows: "No transactions found in that file.",
  empty_file: "The file is empty.",
  gateway_unreachable: "Hearth's server isn't reachable.",
  bad_schema_version: "That file isn't a Hearth export.",
};

export function explain(result) {
  const text = REASONS[result.reason] || `Sorry, that didn't work (${result.reason}).`;
  return result.field ? `${text} (${result.field})` : text;
}
