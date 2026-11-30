// HUB-UI-004 Family: members, pets, check-ups, vehicles, home, documents, schemes, chores, medicines.
// HUB-DATA-002: no fields for NHS numbers, full dates of birth, addresses, phones, schools.
import { UK14, memberName, pounds, pretty, recordEditor } from "../dom.js";

const CHECKUPS = ["dental", "eye", "hearing", "gp_review", "vaccination", "other"];
const DOCUMENTS = ["passport", "driving_licence", "ehic_ghic", "railcard", "other"];

export async function render(root, ctx) {
  const who = (r) => (r.memberId ? memberName(ctx, r.memberId) : "Family");
  root.replaceChildren(
    recordEditor(ctx, {
      section: "members", title: "People", addLabel: "Add person",
      intro: "First names and birth year only. Hearth never asks for full dates of birth, NHS numbers or addresses.",
      summary: (m) => `${m.firstName} · ${m.role}${m.birthYear ? ` · born ${m.birthYear}` : ""}` +
        `${m.sizes?.clothing ? ` · clothes ${m.sizes.clothing}` : ""}${m.sizes?.shoe ? ` · shoes ${m.sizes.shoe}` : ""}` +
        `${m.allergens?.length ? ` · allergens: ${m.allergens.map(pretty).join(", ")}` : ""}`,
      fields: [
        { key: "firstName", label: "First name", required: true, max: 30 },
        { key: "role", label: "Role", type: "select", required: true, options: ["adult", "child"], default: "child" },
        { key: "birthYear", label: "Birth year", type: "number", min: 1900, maxValue: 2100 },
        { key: "sizes", label: "Sizes", type: "obj", fields: [
          { key: "clothing", label: "Clothing", max: 20 },
          { key: "shoe", label: "Shoe", max: 20 },
          { key: "checked", label: "Last checked", type: "date" }] },
        { key: "dietary", label: "Dietary needs", type: "tags", placeholder: "vegetarian, halal" },
        { key: "allergens", label: "Allergens (UK 14)", type: "multi", options: UK14 },
      ],
    }),
    recordEditor(ctx, {
      section: "pets", title: "Pets", addLabel: "Add pet",
      summary: (p) => `${p.name}${p.species ? ` · ${p.species}` : ""}${p.food ? ` · ${p.food}` : ""}`,
      fields: [
        { key: "name", label: "Name", required: true, max: 30 },
        { key: "species", label: "Species", max: 30 },
        { key: "food", label: "Food", max: 80 },
        { key: "treatments", label: "Treatments", type: "rows", itemLabel: "treatment", fields: [
          { key: "kind", label: "Kind", required: true, max: 30 },
          { key: "intervalWeeks", label: "Every (weeks)", type: "number", min: 1, maxValue: 104 },
          { key: "last", label: "Last given", type: "date" }] },
        { key: "vaccines", label: "Vaccines", type: "rows", itemLabel: "vaccine", fields: [
          { key: "name", label: "Vaccine", required: true, max: 40 },
          { key: "due", label: "Due", type: "date" }] },
      ],
    }),
    recordEditor(ctx, {
      section: "checkups", title: "Check-ups", addLabel: "Add check-up",
      summary: (c) => `${who(c)} · ${pretty(c.kind)} every ${c.intervalMonths} months` +
        `${c.lastDone ? ` · last ${c.lastDone}` : ""}${c.bookedFor ? ` · booked ${c.bookedFor}` : ""}`,
      fields: [
        { key: "memberId", label: "Who", type: "member", required: true, emptyLabel: "Choose" },
        { key: "kind", label: "Kind", type: "select", required: true, options: CHECKUPS },
        { key: "intervalMonths", label: "Every (months)", type: "number", required: true, min: 1, maxValue: 120, default: 6 },
        { key: "lastDone", label: "Last done", type: "date" },
        { key: "bookedFor", label: "Booked for", type: "date" },
      ],
    }),
    recordEditor(ctx, {
      section: "vehicles", title: "Vehicles", addLabel: "Add vehicle",
      intro: "No registration numbers needed.",
      summary: (v) => `${v.label}${v.motDue ? ` · MOT ${v.motDue}` : ""}${v.serviceDue ? ` · service ${v.serviceDue}` : ""}${v.taxDue ? ` · tax ${v.taxDue}` : ""}`,
      fields: [
        { key: "label", label: "Name", required: true, max: 40 },
        { key: "motDue", label: "MOT due", type: "date" },
        { key: "serviceDue", label: "Service due", type: "date" },
        { key: "taxDue", label: "Tax due", type: "date" },
      ],
    }),
    recordEditor(ctx, {
      section: "home", title: "Home maintenance", addLabel: "Add job",
      summary: (j) => `${pretty(j.kind)} every ${j.intervalMonths} months${j.lastDone ? ` · last ${j.lastDone}` : ""}`,
      fields: [
        { key: "kind", label: "Job", required: true, max: 40, hint: "e.g. boiler_service" },
        { key: "intervalMonths", label: "Every (months)", type: "number", required: true, min: 1, maxValue: 120, default: 12 },
        { key: "lastDone", label: "Last done", type: "date" },
      ],
    }),
    recordEditor(ctx, {
      section: "documents", title: "Documents", addLabel: "Add document",
      intro: "Kind and expiry month only, never document numbers.",
      summary: (d) => `${who(d)} · ${pretty(d.kind)} · expires ${d.expires}`,
      fields: [
        { key: "memberId", label: "Whose", type: "member" },
        { key: "kind", label: "Kind", type: "select", required: true, options: DOCUMENTS },
        { key: "expires", label: "Expiry month", type: "month", required: true },
      ],
    }),
    recordEditor(ctx, {
      section: "schemes", title: "Schemes and reconfirmations", addLabel: "Add scheme",
      summary: (s) => `${s.name} · next ${s.next}${s.intervalMonths ? ` · every ${s.intervalMonths} months` : ""}`,
      fields: [
        { key: "name", label: "Name", required: true, max: 60 },
        { key: "next", label: "Next due", type: "date", required: true },
        { key: "intervalMonths", label: "Every (months)", type: "number", min: 1, maxValue: 60 },
      ],
    }),
    recordEditor(ctx, {
      section: "chores", title: "Chores and pocket money", addLabel: "Add chore",
      summary: (c) => `${who(c)} · ${c.title} · ${c.valueP ? pounds(c.valueP) : "no pay"}`,
      fields: [
        { key: "memberId", label: "Who", type: "member", required: true, emptyLabel: "Choose" },
        { key: "title", label: "Chore", required: true, max: 60 },
        { key: "valueP", label: "Pays (£)", type: "money" },
      ],
    }),
    recordEditor(ctx, {
      section: "medicines", title: "Medicines", addLabel: "Add medicine",
      summary: (m) => `${who(m)} · ${m.label} · ${(m.times || []).join(", ")} · ${m.from} to ${m.to}`,
      fields: [
        { key: "memberId", label: "Who", type: "member" },
        { key: "label", label: "Medicine", required: true, max: 60, hint: "As prescribed; Hearth gives no dosing advice." },
        { key: "times", label: "Times", type: "tags", placeholder: "08:00, 20:00" },
        { key: "from", label: "From", type: "date", required: true },
        { key: "to", label: "To", type: "date", required: true },
      ],
    }),
  );
}
