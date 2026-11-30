// HUB-UI-005 Occasions: birthdays and events with budget and status; trips with packing lists.
import { post } from "../api.js";
import { h, memberName, pounds, pretty, recordEditor, section } from "../dom.js";

const STATUS = ["idea", "chosen", "bought", "wrapped", "given"];
const DEFAULT_PACKING = {
  child: ["Pyjamas", "Toothbrush", "Clothes for each day", "Coat", "Comfort toy", "Swimwear"],
  adult: ["Phone charger", "Toiletries", "Clothes for each day", "Coat", "Medicines"],
  family: ["First aid kit", "Snacks for the journey", "Travel documents"],
};

function packingList(ctx, trip) {
  const items = trip.packing || [];
  const save = async (packing) => ctx.after(await post("/api/update", { op: "packing_set", id: trip.id, fields: { packing } }));
  const defaults = () => {
    const out = DEFAULT_PACKING.family.map((item) => ({ item }));
    for (const m of ctx.state.members) {
      for (const item of DEFAULT_PACKING[m.role]) out.push({ item, memberId: m.id, packed: false });
    }
    return out;
  };
  const list = h("ul", { class: "plain" }, items.map((p, i) => {
    const id = `pack-${trip.id}-${i}`;
    const box = h("input", {
      type: "checkbox", id, checked: Boolean(p.packed),
      onchange: () => save(items.map((x, j) => (j === i ? { ...x, packed: box.checked } : x))),
    });
    return h("li", {}, h("label", { class: "check", for: id }, box, ` ${p.memberId ? `${memberName(ctx, p.memberId)}: ` : ""}${p.item}`));
  }));
  return h("div", { class: "packing" },
    h("h4", {}, `${trip.title}: packing (${items.filter((p) => p.packed).length}/${items.length})`),
    items.length ? list : h("p", { class: "muted" }, "No packing list yet."),
    h("div", { class: "buttons" },
      h("button", { type: "button", class: "small secondary", onclick: () => save(defaults()) }, items.length ? "Reset to default list" : "Use default list"),
      h("button", { type: "button", class: "small secondary", "aria-label": `Ask assistant about packing for ${trip.title}`,
        onclick: () => ctx.ask(`Make a packing list for ${trip.title}, ${trip.from} to ${trip.to}.`) }, "Ask assistant")));
}

export async function render(root, ctx) {
  const trips = ctx.state.trips || [];
  root.replaceChildren(
    recordEditor(ctx, {
      section: "occasions", title: "Birthdays and occasions", addLabel: "Add occasion",
      summary: (o) => `${o.date} · ${o.who}'s ${o.kind} · ${pretty(o.status)}${o.budgetP ? ` · budget ${pounds(o.budgetP)}` : ""}` +
        `${o.ideas?.length ? ` · ideas: ${o.ideas.join(", ")}` : ""}`,
      fields: [
        { key: "who", label: "Who", required: true, max: 40 },
        { key: "kind", label: "Occasion", type: "select", required: true, options: ["birthday", "anniversary", "christmas", "other"] },
        { key: "date", label: "Date", type: "date", required: true },
        { key: "budgetP", label: "Budget (£)", type: "money" },
        { key: "status", label: "Status", type: "select", required: true, options: STATUS, default: "idea" },
        { key: "ideas", label: "Gift ideas", type: "tags" },
      ],
    }),
    recordEditor(ctx, {
      section: "trips", title: "Trips", addLabel: "Add trip",
      summary: (t) => `${t.title} · ${t.from} to ${t.to}`,
      fields: [
        { key: "title", label: "Trip", required: true, max: 60 },
        { key: "from", label: "From", type: "date", required: true },
        { key: "to", label: "To", type: "date", required: true },
      ],
    }),
    trips.length ? section("Packing lists", trips.map((t) => packingList(ctx, t))) : null,
  );
}
