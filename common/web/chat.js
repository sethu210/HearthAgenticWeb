// Shared chat panel (ARC-CHAT-001/003). Mounts on every element with [data-chat].
// Talks only to this site's gateway: POST /api/chat, server-sent events back.

const SESSION_KEY = "chatSession";

function sessionId() {
  try {
    let id = sessionStorage.getItem(SESSION_KEY);
    if (!id) {
      id = crypto.randomUUID();
      sessionStorage.setItem(SESSION_KEY, id);
    }
    return id;
  } catch {
    return (window.__chatSession ||= crypto.randomUUID());
  }
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text; // never innerHTML: model text is untrusted
  return node;
}

async function* readEvents(response) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      let event = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      try {
        yield { event, data: JSON.parse(data) };
      } catch {
        /* ignore malformed block */
      }
    }
  }
}

// HUB-CHAT-002 cards (already validated by the gateway). Clicking a choice sends its value.
function renderCards(cards, root, sendText) {
  const box = el("div", "chat-cards");
  for (const card of cards || []) {
    if (card.type === "choice") {
      const group = el("div", "chat-card");
      group.setAttribute("role", "group");
      group.setAttribute("aria-label", card.title);
      group.append(el("p", "chat-card-title", card.title));
      const buttons = card.options.map((option) => {
        const button = el("button", "chat-choice", option.label);
        button.type = "button";
        button.addEventListener("click", () => {
          buttons.forEach((b) => { b.disabled = true; });
          button.classList.add("chosen");
          sendText(option.value, option.label);
        });
        return button;
      });
      group.append(...buttons);
      box.append(group);
    } else if (card.type === "confirm") {
      const group = el("div", "chat-card chat-confirm");
      group.append(el("p", "chat-card-title", card.summary), el("p", "", `Price: ${card.priceLabel}`));
      const link = el("a", "chat-confirm-link", `Confirm at ${card.partnerName}`);
      link.href = card.confirmUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.addEventListener("click", () => root.dispatchEvent(new CustomEvent("chat:confirm", { detail: card })));
      group.append(link, el("p", "chat-card-note", "You check the details and book on their page. Nothing is booked until you do."));
      box.append(group);
    } else if (card.type === "allow") {
      const group = el("div", "chat-card");
      group.append(el("p", "chat-card-title", `Allow Hearth to ask ${card.partnerName}?`));
      const button = el("button", "chat-choice", "Allow");
      button.type = "button";
      button.addEventListener("click", () => {
        button.disabled = true;
        root.dispatchEvent(new CustomEvent("chat:allow", { detail: { ...card, lastText: root.lastUserText } }));
      });
      group.append(button);
      box.append(group);
    }
  }
  return box.childElementCount ? box : null;
}

function mount(root) {
  const log = el("div", "chat-log");
  log.setAttribute("role", "log");
  log.setAttribute("aria-live", "polite");
  const form = el("form", "chat-form");
  const label = el("label", "visually-hidden", "Message");
  const input = el("textarea", "chat-input");
  input.id = `chat-input-${Math.random().toString(36).slice(2, 8)}`;
  label.htmlFor = input.id;
  input.rows = 2;
  input.maxLength = 4000;
  input.placeholder = root.dataset.placeholder || "Ask a question";
  const send = el("button", "chat-send", "Send");
  send.type = "submit";
  const status = el("p", "chat-status");
  form.append(label, input, send);
  root.append(log, form, status);

  if (root.dataset.greeting) log.append(el("p", "chat-msg chat-agent", root.dataset.greeting));

  const setBusy = (busy) => {
    send.disabled = busy;
    input.disabled = busy;
  };

  // Other page code can send a message: el.dispatchEvent(new CustomEvent("chat:send", {detail: text})).
  // A choice card sends its value but shows its label (HUB-CHAT-002): values can carry ids.
  let shownAs = null;
  root.addEventListener("chat:send", (event) => {
    if (send.disabled || typeof event.detail !== "string") return;
    input.value = event.detail;
    form.requestSubmit();
  });

  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    log.append(el("p", "chat-msg chat-user", shownAs || text));
    shownAs = null;
    root.lastUserText = text;            // the Allow card re-sends it (HUB-PRIV-004)
    input.value = "";
    setBusy(true);
    status.textContent = "Thinking…";
    const progress = el("ul", "chat-progress");
    log.append(progress);
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, sessionId: sessionId() }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        const offline = body.reason === "assistant_offline";
        log.append(el("p", "chat-msg chat-error",
          offline ? "Assistant offline. The rest of this page still works." : `Sorry, that didn't work (${body.reason || response.status}).`));
        return;
      }
      for await (const { event, data } of readEvents(response)) {
        if (event === "progress") {
          progress.append(el("li", "", `${data.origin || "agent"}: ${data.text}`));
        } else if (event === "answer") {
          if (data.text) log.append(el("p", "chat-msg chat-agent", data.text));
          const cards = renderCards(data.cards, root, (text, label) => {
            input.value = text;
            shownAs = label || null;
            form.requestSubmit();
          });
          if (cards) log.append(cards);
          root.dispatchEvent(new CustomEvent("chat:answer", { detail: data }));
        } else if (event === "changes") {
          // Hearth: the assistant changed records; the page offers Undo (HUB-OPS-003).
          root.dispatchEvent(new CustomEvent("chat:changes", { detail: data.items || [] }));
        } else if (event === "error") {
          log.append(el("p", "chat-msg chat-error", `Sorry, that didn't work (${data.reason}).`));
        }
      }
    } catch {
      log.append(el("p", "chat-msg chat-error", "Assistant offline. The rest of this page still works."));
    } finally {
      if (!progress.childElementCount) progress.remove();
      status.textContent = "";
      setBusy(false);
      input.focus();
      log.scrollTop = log.scrollHeight;
    }
  });
}

document.querySelectorAll("[data-chat]").forEach(mount);
