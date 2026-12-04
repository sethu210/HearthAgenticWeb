"""Bank CSV parsing, categories, recurring payments, weekly spend (HUB-LOGIC-005..008)."""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from statistics import median
from typing import Any

from hearth.logic.dates import label, money_label, parse_date, week_start
from hearth.schema import BUDGET_KEYS, CATEGORIES

MAX_ROWS = 5000
MAX_DESC = 80

# ---------------------------------------------------------------- HUB-LOGIC-005 parseCsv

DATE_HEADERS = ("date", "transaction date", "posting date", "posted date", "completed date",
                "date posted", "value date")
DESC_HEADERS = ("description", "transaction description", "details", "narrative", "name",
                "payee", "merchant", "memo", "reference", "transaction details")
AMOUNT_HEADERS = ("amount", "value", "amount (gbp)", "amount(gbp)", "amount (£)", "amount(£)",
                  "transaction amount", "gbp amount")
OUT_HEADERS = ("paid out", "money out", "debit", "debit amount", "out", "withdrawals",
               "payments", "paid out (£)", "debit (£)")
IN_HEADERS = ("paid in", "money in", "credit", "credit amount", "in", "deposits",
              "receipts", "paid in (£)", "credit (£)")

_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_DMY = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})$")
_D_MON_Y = re.compile(r"^(\d{1,2})[ -]([A-Za-z]{3})[a-z]*[ -](\d{2}|\d{4})$")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ].*)?$")
# HUB-DATA-002: no account numbers, sort codes or card numbers in stored descriptions.
_LONG_DIGITS = re.compile(r"\d[\d -]{4,}\d")


def parse_bank_date(text: str) -> date | None:
    """DD/MM/YYYY (UK order), DD/MM/YY, DD Mon YYYY, or ISO."""
    text = text.strip()
    try:
        if m := _ISO.match(text):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := _DMY.match(text):
            year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            return date(year, int(m[2]), int(m[1]))
        if m := _D_MON_Y.match(text):
            month = _MONTHS.get(m[2].lower())
            if month:
                year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
                return date(year, month, int(m[1]))
    except ValueError:
        return None
    return None


def parse_amount_pence(text: str) -> int | None:
    """'£1,234.56' / '-12.99' / '(12.99)' / '12.99 DR' -> pence. Empty -> None."""
    text = text.strip().replace("£", "").replace(",", "").replace(" ", "").replace("GBP", "")
    if not text:
        return None
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    if text.upper().endswith("DR"):
        negative, text = True, text[:-2]
    elif text.upper().endswith("CR"):
        text = text[:-2]
    if text.startswith("-"):
        negative, text = not negative, text[1:]
    elif text.startswith("+"):
        text = text[1:]
    try:
        value = (Decimal(text) * 100).quantize(Decimal(1))
    except InvalidOperation:
        return None
    return -int(value) if negative else int(value)


def clean_desc(text: str) -> str:
    text = _LONG_DIGITS.sub("…", " ".join(text.split()))
    return text[:MAX_DESC]


def _find(headers: list[str], names: tuple[str, ...]) -> int | None:
    for name in names:                      # priority order
        if name in headers:
            return headers.index(name)
    return None


def _detect(row: list[str]) -> dict[str, int] | None:
    headers = [cell.strip().lower() for cell in row]
    columns = {"date": _find(headers, DATE_HEADERS), "desc": _find(headers, DESC_HEADERS),
               "amount": _find(headers, AMOUNT_HEADERS), "out": _find(headers, OUT_HEADERS),
               "in": _find(headers, IN_HEADERS)}
    if columns["date"] is None or columns["desc"] is None:
        return None
    if columns["amount"] is None and columns["out"] is None and columns["in"] is None:
        return None
    return {k: v for k, v in columns.items() if v is not None}


def parse_csv(text: str) -> dict[str, Any]:
    """HUB-LOGIC-005. Returns {ok, transactions:[{date, desc, amountP}], skipped} or a refusal.

    The header row may follow preamble lines (some banks put the account name first).
    Only date, description and amount are kept; every other column is dropped.
    """
    if not isinstance(text, str) or not text.strip():
        return {"ok": False, "reason": "empty_file"}
    text = text.lstrip("﻿")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    columns = None
    header_index = 0
    for index, row in enumerate(rows[:20]):
        columns = _detect(row)
        if columns:
            header_index = index
            break
    if not columns:
        return {"ok": False, "reason": "columns_not_detected",
                "detail": "Need a date column, a description column, and either an amount "
                          "column or paid in / paid out columns."}

    transactions, skipped = [], 0
    for row in rows[header_index + 1:]:
        if not any(cell.strip() for cell in row):
            continue
        if len(transactions) >= MAX_ROWS:
            return {"ok": False, "reason": "too_many_rows", "max": MAX_ROWS}

        def cell(key: str) -> str:
            index = columns.get(key)
            return row[index] if index is not None and index < len(row) else ""

        day = parse_bank_date(cell("date"))
        desc = clean_desc(cell("desc"))
        if "amount" in columns:
            amount = parse_amount_pence(cell("amount"))
        else:
            out_p = parse_amount_pence(cell("out")) if "out" in columns else None
            in_p = parse_amount_pence(cell("in")) if "in" in columns else None
            amount = None if out_p is None and in_p is None else (in_p or 0) - abs(out_p or 0)
        if day is None or amount is None or not desc:
            skipped += 1
            continue
        transactions.append({"date": day.isoformat(), "desc": desc, "amountP": amount})
    if not transactions:
        return {"ok": False, "reason": "no_rows", "skipped": skipped}
    transactions.sort(key=lambda t: t["date"])
    return {"ok": True, "transactions": transactions, "skipped": skipped}


# ---------------------------------------------------------------- HUB-LOGIC-006 categorise

_PREFIXES = re.compile(r"^(card payment to|card purchase|direct debit to|direct debit|dd|so|"
                       r"standing order|fpo|fpi|pos|vis|bgc|contactless|paypal \*|pp\*)\s+", re.I)
RULES: tuple[tuple[str, tuple[str, ...]], ...] = (     # first match wins: specific before general
    ("mobile", ("TESCO MOBILE", "SKY MOBILE", "VODAFONE", "GIFFGAFF", "EE", "O2", "THREE",
                "VOXI", "SMARTY", "LEBARA", "ID MOBILE")),
    ("eating_out", ("UBER EATS", "DELIVEROO", "JUST EAT", "MCDONALDS", "MCDONALD", "GREGGS",
                    "COSTA", "STARBUCKS", "PRET", "NANDOS", "PIZZA", "KFC", "WAGAMAMA", "CAFE")),
    ("subscriptions", ("NETFLIX", "SPOTIFY", "DISNEY", "AMAZON PRIME", "PRIME VIDEO", "NOW TV",
                       "NOWTV", "APPLE", "ICLOUD", "YOUTUBE", "AUDIBLE",
                       "XBOX", "PLAYSTATION", "PARAMOUNT", "BRITBOX", "GOOGLE STORAGE")),
    ("groceries", ("TESCO", "SAINSBURYS", "SAINSBURY", "ASDA", "ALDI", "LIDL", "MORRISONS",
                   "WAITROSE", "COOP", "CO OP", "ICELAND", "OCADO", "M S FOOD", "HARROWMERE LARDER")),
    ("energy", ("OCTOPUS", "BRITISH GAS", "EDF", "EON", "E ON", "OVO", "SCOTTISH POWER",
                "SO ENERGY", "UTILITA")),
    ("broadband", ("BT", "SKY", "VIRGIN MEDIA", "PLUSNET", "TALKTALK", "HYPEROPTIC",
                   "COMMUNITY FIBRE", "VODAFONE BROADBAND")),
    ("insurance", ("INSURANCE", "AVIVA", "ADMIRAL", "DIRECT LINE", "LV", "CHURCHILL", "AXA",
                   "HASTINGS", "PETPLAN")),
    ("transport", ("TFL", "TRAINLINE", "UBER", "SHELL", "BP", "ESSO", "TEXACO", "PARKING",
                   "NATIONAL RAIL", "STAGECOACH", "ARRIVA", "FIRST BUS", "DVLA")),
    ("childcare", ("NURSERY", "CHILDMINDER", "AFTER SCHOOL", "BREAKFAST CLUB", "HOLIDAY CLUB",
                   "CHILDCARE", "LITTLE NEST")),
)
_RULE_PATTERNS = tuple((category, tuple(re.compile(rf"\b{re.escape(k)}\b") for k in keys))
                       for category, keys in RULES)


def normalise_payee(desc: str) -> str:
    """'CARD PAYMENT TO NETFLIX.COM 12/11' -> 'NETFLIX'. Used to group and override."""
    text = desc.strip()
    for _ in range(2):
        text = _PREFIXES.sub("", text)
    text = text.split("*")[0]
    text = re.sub(r"(?i)\bwww\.|\.(com|co\.uk|uk|net)\b", " ", text)
    text = re.sub(r"(?i)\b(ltd|limited|plc|uk|gb|london|online)\b", " ", text)
    text = re.sub(r"\S*\d\S*", " ", text)                  # refs and store numbers
    text = re.sub(r"[^A-Za-z& ]+", " ", text).replace("&", " ")
    words = text.upper().split()
    return " ".join(words[:4])


def categorise(tx: dict, overrides: dict[str, str] | None = None) -> str:
    """HUB-LOGIC-006: the user's override for this payee, else the first matching rule."""
    payee = normalise_payee(tx["desc"])
    if overrides and payee in overrides:
        return overrides[payee]
    haystack = " " + payee + " "
    for category, patterns in _RULE_PATTERNS:
        if any(p.search(haystack) for p in patterns):
            return category
    return "other"


def with_categories(txs: list[dict], overrides: dict[str, str] | None = None) -> list[dict]:
    """Recomputed on every read, so a new override applies to past transactions too."""
    return [{**tx, "category": categorise(tx, overrides)} for tx in txs]


# ---------------------------------------------------------------- HUB-LOGIC-007 recurring

MONTHLY = (25, 35)
YEARLY = (350, 380)
# "Similar" subscriptions (HUB-LOGIC-007 duplicates): same group, both monthly.
SIMILAR_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("video streaming", ("NETFLIX", "DISNEY", "AMAZON PRIME", "PRIME VIDEO", "NOW TV", "NOWTV",
                         "PARAMOUNT", "BRITBOX", "APPLE TV")),
    ("music streaming", ("SPOTIFY", "APPLE MUSIC", "YOUTUBE MUSIC", "AMAZON MUSIC", "DEEZER", "TIDAL")),
    ("cloud storage", ("ICLOUD", "GOOGLE STORAGE", "DROPBOX", "ONEDRIVE")),
)


def similar_group(payee: str, category: str) -> str | None:
    if category == "broadband":
        return "broadband"
    if category != "subscriptions":
        return None
    haystack = f" {payee} "
    for group, keys in SIMILAR_GROUPS:
        if any(f" {k} " in haystack for k in keys):
            return group
    return None


def _cadence(gaps: list[int]) -> str | None:
    if not gaps:
        return None
    if all(MONTHLY[0] <= g <= MONTHLY[1] for g in gaps):
        return "monthly"
    if all(YEARLY[0] <= g <= YEARLY[1] for g in gaps):
        return "yearly"
    return None


def recurring(txs: list[dict], overrides: dict[str, str] | None = None) -> list[dict]:
    """HUB-LOGIC-007. Outgoing payments to one payee at ~monthly (25–35 days) or ~yearly
    (350–380 days) intervals, at least 2 occurrences. Amounts are positive pence."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for tx in txs:
        if tx["amountP"] < 0:
            groups[normalise_payee(tx["desc"])].append(tx)
    found = []
    for payee, items in groups.items():
        if not payee or len(items) < 2:
            continue
        items.sort(key=lambda t: t["date"])
        days = [parse_date(t["date"]) for t in items]
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        cadence = _cadence(gaps)
        if cadence is None:
            continue
        last, prev = -items[-1]["amountP"], -items[-2]["amountP"]
        category = categorise(items[-1], overrides)
        found.append({
            "payee": payee, "category": category, "cadence": cadence, "count": len(items),
            "lastIso": days[-1].isoformat(), "lastDateLabel": label(days[-1]),
            "lastP": last, "lastLabel": money_label(last),
            "prevP": prev, "prevLabel": money_label(prev),
            "priceRise": last > prev, "duplicates": [], "group": similar_group(payee, category),
            "medianGapDays": int(median(gaps)),
        })
    by_group: dict[str, list[dict]] = defaultdict(list)
    for item in found:
        if item["group"] and item["cadence"] == "monthly":
            by_group[item["group"]].append(item)
    for items in by_group.values():
        if len(items) >= 2:
            for item in items:
                item["duplicates"] = sorted(o["payee"] for o in items if o is not item)
    found.sort(key=lambda r: (r["category"], r["payee"]))
    return found


# ---------------------------------------------------------------- HUB-LOGIC-008 weekly

def budget_key(category: str) -> str:
    return "weekly" + "".join(part.title() for part in category.split("_")) + "P"


def weekly(txs: list[dict], budgets: dict[str, int], week_start_iso: str,
           overrides: dict[str, str] | None = None) -> dict[str, Any]:
    """HUB-LOGIC-008. Outgoing spend Mon–Sun by category vs budget."""
    start = week_start(parse_date(week_start_iso))
    end = start + timedelta(days=6)
    spent: dict[str, int] = defaultdict(int)
    for tx in txs:
        if tx["amountP"] < 0 and start.isoformat() <= tx["date"] <= end.isoformat():
            spent[categorise(tx, overrides)] += -tx["amountP"]
    categories = []
    for category in CATEGORIES:
        budget = budgets.get(budget_key(category))
        if category not in spent and budget is None:
            continue
        value = spent.get(category, 0)
        row = {"category": category, "spentP": value, "spentLabel": money_label(value)}
        if budget is not None:
            row.update(budgetP=budget, budgetLabel=money_label(budget), over=value > budget)
        categories.append(row)
    total = sum(spent.values())
    result = {"weekStartIso": start.isoformat(), "weekStartLabel": label(start),
              "weekEndIso": end.isoformat(), "totalP": total, "totalLabel": money_label(total),
              "categories": categories}
    if "weeklySpendP" in budgets:
        result.update(budgetP=budgets["weeklySpendP"],
                      budgetLabel=money_label(budgets["weeklySpendP"]),
                      over=total > budgets["weeklySpendP"])
    return result


assert set(BUDGET_KEYS) == {"weeklySpendP", *(budget_key(c) for c in CATEGORIES)}
