// HUB-UI-007 Privacy: receipt, AI provider host, what is stored, export and delete.
import { get, post } from "../api.js";
import { h, section, toast } from "../dom.js";

export async function render(root, ctx) {
  const receipt = ctx.state.receipt || [];
  const receiptText = receipt.map((r) => `${r.at} ${r.partnerName || r.partner} [${r.outcome}] ${r.requestText || ""}`).join("\n");
  const directory = await get("/api/partners");
  root.replaceChildren(
    section("Privacy receipt",
      h("p", { class: "muted" }, "Every request Hearth's assistant sends to a Harrowmere business is listed here in full, including refused ones."),
      receipt.length
        ? h("ol", { class: "receipt" }, [...receipt].reverse().map((r) => h("li", {},
          h("strong", {}, `${r.partnerName || r.partner} · ${r.outcome}`),
          h("small", { class: "muted" }, ` ${new Date(r.at).toLocaleString("en-GB")}`),
          r.requestText ? h("p", { class: "request" }, "Sent: ", r.requestText) : null,
          r.responseText ? h("p", { class: "muted" }, "Answer: ", r.responseText) : null,
          r.reason ? h("p", { class: "muted" }, `Reason: ${r.reason}`) : null,
          r.ref ? h("p", {}, `Booking ref ${r.ref}`) : null)))
        : h("p", {}, "No requests have been sent to any business yet."),
      h("div", { class: "buttons" },
        h("button", {
          type: "button", class: "secondary", disabled: !receipt.length,
          onclick: async () => { await navigator.clipboard.writeText(receiptText); toast("Receipt copied"); },
        }, "Copy"),
        h("button", {
          type: "button", class: "secondary", disabled: !receipt.length,
          onclick: () => ctx.confirm("Clear the privacy receipt?", async () => ctx.after(await post("/api/receipt/clear"))),
        }, "Clear receipt"))),
    section("AI provider",
      h("p", {}, "Your messages to the assistant, and the household data it reads to answer, are sent to: ",
        h("strong", {}, ctx.info.providerHost), "."),
      h("p", { class: "muted" }, "Pages, forms and calculations work without the assistant and never leave this computer.")),
    section("What Hearth stores",
      h("ul", {},
        h("li", {}, "Everything is in one local file (data/hearth.db) on this computer."),
        h("li", {}, "First names and birth years only: no full dates of birth, NHS numbers, addresses, phone numbers or school names."),
        h("li", {}, "Bank statements: only date, description and amount. Long numbers are masked and the file isn't kept."),
        h("li", {}, "Bookings: the business, reference, date and service. What you type on a business's own page stays with that business."))),
    section("Allowed partners",
      h("p", { class: "muted" }, "Hearth's assistant only contacts the businesses you switch on here. It sends a short request with no names, and every request is listed in the receipt above."),
      directory.ok
        ? h("ul", { class: "partner-switches" }, directory.partners.map((p) => h("li", {},
          h("label", {},
            h("input", {
              type: "checkbox", checked: p.allowed,
              onchange: async (event) => {
                const on = event.target.checked;
                const result = await post("/api/partners/allow", { partner: p.id, allowed: on });
                if (!result.ok) event.target.checked = !on;
                toast(result.ok ? `${p.name}: ${on ? "allowed" : "not allowed"}` : "Couldn't change that", { error: !result.ok });
              },
            }),
            ` ${p.name}`),
          h("span", { class: "muted" }, p.built ? ` · ${p.services.join(", ")}` : " · coming later"))))
        : h("p", { class: "form-error" }, "Couldn't load the businesses.")),
    section("Your data",
      h("p", {}, "Export, import or delete everything in ", h("a", { href: "#settings" }, "Settings"), ".")),
  );
}
