"""Chat cards (HUB-CHAT-002, ARC-CHAT-002): parse and validate one ```cards block.

The block is removed from the answer text. Invalid cards are dropped. A confirm card's
confirmUrl must start with that partner's own gateway origin from config.
"""

from __future__ import annotations

import json
import re
from typing import Any

BLOCK = re.compile(r"```cards\s*(.*?)```", re.S)
MAX_CARDS = 3
MAX_OPTIONS = 6


def _text(value: Any, limit: int, minimum: int = 1) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if minimum <= len(value) <= limit else None


def validate_card(card: Any, partners: dict[str, dict[str, str]]) -> dict[str, Any] | None:
    """partners: id -> {"name", "origin"}. Returns a clean card or None."""
    if not isinstance(card, dict):
        return None
    kind = card.get("type")
    if kind == "choice":
        title = _text(card.get("title"), 80)
        options = card.get("options")
        if not title or not isinstance(options, list) or not 1 <= len(options) <= MAX_OPTIONS:
            return None
        clean = []
        for option in options:
            if not isinstance(option, dict):
                return None
            label, value = _text(option.get("label"), 60), _text(option.get("value"), 300)
            if not label or not value:
                return None
            clean.append({"label": label, "value": value})
        return {"type": "choice", "title": title, "options": clean}
    partner = partners.get(card.get("partner")) if isinstance(card.get("partner"), str) else None
    if partner is None:
        return None
    if kind == "allow":
        return {"type": "allow", "partner": card["partner"], "partnerName": partner["name"]}
    if kind == "confirm":
        hold_id = _text(card.get("holdId"), 60)
        summary = _text(card.get("summary"), 200)
        price = _text(card.get("priceLabel"), 40)
        url = _text(card.get("confirmUrl"), 300)
        if not (hold_id and summary and price and url):
            return None
        if not url.startswith(partner["origin"].rstrip("/") + "/"):
            return None
        return {"type": "confirm", "partner": card["partner"], "partnerName": partner["name"],
                "holdId": hold_id, "summary": summary, "priceLabel": price, "confirmUrl": url}
    return None


def extract_cards(text: str, partners: dict[str, dict[str, str]]) -> tuple[str, list[dict[str, Any]]]:
    """Returns (text without card blocks, valid cards from the first block)."""
    blocks = BLOCK.findall(text)
    clean_text = BLOCK.sub("", text).strip()
    if not blocks:
        return clean_text, []
    try:
        data = json.loads(blocks[0])
    except json.JSONDecodeError:
        return clean_text, []
    raw = data.get("cards") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return clean_text, []
    cards = [c for c in (validate_card(card, partners) for card in raw[:MAX_CARDS]) if c]
    return clean_text, cards


def partner_directory(config: dict) -> dict[str, dict[str, str]]:
    from common.config import site_origin
    return {s["id"]: {"name": s["name"], "origin": site_origin(config, s)}
            for s in config["sites"] if s["kind"] != "hub"}


EMPHASIS = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
ALLOW_WORD = re.compile(r"\ballow(ed|s|ing)?\b", re.I)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
TABLE_RULE = re.compile(r"^\s*\|\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|\s*$|^\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+$")


def _table_row(line: str) -> str:
    """'| a | b |' -> 'a · b' (T-804: the chat is plain text, and a table showed its pipes)."""
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 3):
        return line
    return " · ".join(cell.strip() for cell in stripped[1:-1].split("|"))


def _allow_sentence(cards: list[dict[str, Any]]) -> str:
    names = [c.get("partnerName") or c.get("partner", "") for c in cards]
    who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"Press Allow below to let Hearth ask {who}; it then carries on with this request by itself."


def tidy_text(text: str, cards: list[dict[str, Any]]) -> str:
    """ARC-CHAT-002: the chat shows plain text. Drops **bold**/__bold__ markers and, when a
    confirm card is shown, any line that repeats a confirm link (the card's button is the link).
    T-807: with an Allow card, sentences about allowing are replaced by one fixed sentence,
    because the model kept asking the parent to "ask me again" after Allow, which re-sends."""
    urls = [c["confirmUrl"] for c in cards if c.get("type") == "confirm"]
    lines = text.split("\n")
    if urls:
        lines = [line for line in lines
                 if not any(url in line for url in urls) and "/confirm?hold=" not in line]
    allows = [c for c in cards if c.get("type") == "allow"]
    if allows:
        kept = []
        for line in lines:
            sentences = [s for s in SENTENCE_END.split(line) if not ALLOW_WORD.search(s)]
            if sentences or not line.strip():
                kept.append(" ".join(sentences))
        lines = kept + ["", _allow_sentence(allows)]
    lines = [_table_row(line) for line in lines if not TABLE_RULE.match(line)]
    text = EMPHASIS.sub(r"\2", "\n".join(lines))
    return re.sub(r"\n{3,}", "\n\n", text).strip()
