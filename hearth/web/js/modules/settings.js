// HUB-DATA-003 Settings: export, import, demo family, delete all; pantry.
import { post, explain } from "../api.js";
import { h, nextId, section, toast, valueEditor } from "../dom.js";

export async function render(root, ctx) {
  const fileId = nextId("import");
  const file = h("input", { id: fileId, type: "file", accept: "application/json,.json" });
  const importError = h("p", { class: "form-error", role: "alert" });
  const importForm = h("form", { class: "editor" },
    h("div", { class: "field" }, h("label", { for: fileId }, "Hearth export file (.json)"), file),
    importError, h("button", { type: "submit" }, "Import"));
  importForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    importError.textContent = "";
    const chosen = file.files[0];
    if (!chosen) { importError.textContent = "Choose a file first."; return; }
    let doc;
    try {
      doc = JSON.parse(await chosen.text());
    } catch {
      importError.textContent = "That file isn't valid JSON.";
      return;
    }
    ctx.confirm("Replace everything in Hearth with this file?", async () => {
      const result = await post("/api/import", { doc });
      if (!result.ok) { importError.textContent = explain(result); return; }
      toast("Imported");
      ctx.after(result);
    });
  });

  root.replaceChildren(
    valueEditor(ctx, {
      name: "pantry", title: "Pantry staples", value: (ctx.state.pantry || []).map((item) => ({ item })),
      itemLabel: "item", intro: "Things you usually have, so meal plans don't buy them again.",
      fields: [{ key: "item", label: "Item", required: true, max: 40 }],
      map: (rows) => rows.map((r) => r.item),
    }),
    section("Export", h("p", {}, "Download everything Hearth holds as one JSON file."),
      h("a", { class: "button", href: "/api/export", download: "hearth-export.json" }, "Export (.json)")),
    section("Import", h("p", { class: "muted" }, "The file is checked first; an invalid file is refused and nothing changes."), importForm),
    section("Demo family",
      h("p", {}, "Replace your data with the fictional demo family (Sam, Alex, Maya, Leo and Biscuit)."),
      h("button", {
        type: "button", class: "secondary",
        onclick: () => ctx.confirm("Replace everything with the demo family?", async () => ctx.after(await post("/api/demo"))),
      }, "Load demo family")),
    section("Delete all household data",
      h("p", {}, "Deletes the household, the privacy receipt, digests and chat sessions. This can't be undone."),
      h("button", {
        type: "button", class: "danger",
        onclick: () => ctx.confirm("Delete all household data? This can't be undone.", async () => {
          const result = await post("/api/delete-all", { confirm: true });
          if (result.ok) toast("All household data deleted");
          ctx.after(result);
        }),
      }, "Delete all household data")),
  );
}
