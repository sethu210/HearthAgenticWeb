"""ARC-TEST-003: check that no seed first name, pet name or birth year reached a partner.

The words come from the household record itself (not a fixed list), so a changed seed is
still covered. They are matched as whole words: "Sam" matches "Sam's" but not "Sample".
Two places are scanned: partner-server logs (what the partner side saw) and the privacy
receipt's request text (exactly what the relay sent).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable

from hearth import seed


def personal_words(doc: dict[str, Any]) -> list[str]:
    """Seed first names, pet names and birth years, sorted and without duplicates."""
    words = {m.get("firstName") for m in doc.get("members", [])}
    words |= {p.get("name") for p in doc.get("pets", [])}
    words |= {str(m["birthYear"]) for m in doc.get("members", []) if m.get("birthYear")}
    return sorted(w for w in words if w and str(w).strip())


def find_leaks(text: str, words: Iterable[str], source: str) -> list[dict[str, str]]:
    """One entry per match: the word, where it was found and some text around it."""
    leaks = []
    for word in words:
        for match in re.finditer(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text):
            start, end = max(0, match.start() - 40), min(len(text), match.end() + 40)
            leaks.append({"word": word, "source": source,
                          "context": text[start:end].replace("\n", " ")})
    return leaks


def check(doc: dict[str, Any] | None, log_paths: Iterable[Path], since_iso: str = "") -> dict[str, Any]:
    """The ARC-TEST-003 result for receipt entries at or after since_iso and the given logs.

    The words are the seed family's plus those of the stored household (doc, None if there is
    none yet). relayCalls counts receipt entries that reached a partner (outcome "ok" or
    "unknown"); zero means the run never exercised the relay, so a pass proves nothing.
    """
    doc = doc or {}
    words = sorted(set(personal_words(seed.seed())) | set(personal_words(doc)))
    entries = [r for r in doc.get("receipt", []) if (r.get("at") or "") >= since_iso]
    leaks: list[dict[str, str]] = []
    for index, entry in enumerate(entries):
        leaks += find_leaks(entry.get("requestText") or "", words, f"receipt[{index}]")
    scanned = []
    for path in log_paths:
        if path.exists():
            scanned.append(path.name)
            leaks += find_leaks(path.read_text(encoding="utf-8", errors="replace"), words, path.name)
    relay_calls = sum(1 for r in entries if r.get("outcome") in ("ok", "unknown"))
    return {"ok": not leaks, "words": words, "relayCalls": relay_calls, "receiptEntries": len(entries),
            "logs": scanned, "leaks": leaks}
