"""CSV import for eBay orders and supplier tracking files.

Real supplier/eBay exports are messy: title rows above the header, blank
rows, and a dozen spellings of the same column.  This module sniffs the
header row (scoring the first 10 rows against known aliases), maps columns
by alias, tolerates bad rows with a per-row error report instead of
aborting, and deduplicates so re-importing the same file is harmless.
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from pathlib import Path

# Canonical field -> accepted header spellings (compared after normalising
# case, spaces and punctuation away).
ORDER_ALIASES: dict[str, tuple[str, ...]] = {
    "order_id": ("order id", "order number", "order no", "ebay order id",
                 "ebay order number", "order"),
    "item_number": ("item number", "item id", "ebay item number", "ebay item id",
                    "listing id", "item no"),
    "sku": ("custom label sku", "custom label", "sku", "seller sku", "custom sku"),
    "title": ("item title", "title", "product title", "listing title", "item name"),
    "buyer": ("buyer", "buyer username", "buyer name", "username", "buyer id"),
    "sale_date": ("sale date", "sold date", "order date", "date sold",
                  "purchase date", "sold on"),
    "handling_days": ("handling days", "handling time", "handling time days",
                      "dispatch days", "handling"),
    "ship_by_date": ("ship by date", "ship by", "dispatch by date", "handling deadline",
                     "ship by deadline"),
    "transaction_id": ("transaction id", "transaction number", "transaction no"),
}

TRACKING_ALIASES: dict[str, tuple[str, ...]] = {
    "order_id": ORDER_ALIASES["order_id"],
    "tracking_number": ("tracking number", "tracking", "tracking id", "tracking no",
                        "shipment tracking number", "carrier tracking number"),
    "carrier_declared": ("carrier", "shipping carrier", "shipping carrier used",
                         "courier", "shipping service", "service"),
    "shipped_date": ("shipped date", "ship date", "date shipped", "dispatch date",
                     "shipped on"),
    "uploaded_date": ("uploaded date", "upload date", "tracking uploaded date",
                      "date uploaded"),
}

_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%d-%b-%Y",
                 "%d %b %Y", "%b %d %Y", "%B %d %Y", "%d-%m-%Y", "%m-%d-%Y")


def normalise_header(cell: str) -> str:
    """Lowercase a header cell and collapse punctuation/space for matching."""
    text = re.sub(r"[^a-z0-9]+", " ", (cell or "").strip().lower())
    return re.sub(r"\s+", " ", text).strip()


def _alias_index(aliases: dict[str, tuple[str, ...]]) -> dict[str, str]:
    index: dict[str, str] = {}
    for field, spellings in aliases.items():
        index[normalise_header(field)] = field
        for spelling in spellings:
            index[normalise_header(spelling)] = field
    return index


def find_header_row(rows: list[list[str]], aliases: dict[str, tuple[str, ...]],
                    scan: int = 10) -> tuple[int, dict[int, str]] | None:
    """Score the first ``scan`` rows and return (row_index, {col: field}).

    A row scores one point per cell that matches a known alias.  Title and
    blank rows score 0-1; a real header scores several.  The best row wins,
    so exports with a report title above the header still import.
    """
    index = _alias_index(aliases)
    best: tuple[int, int, dict[int, str]] | None = None  # (score, row, mapping)
    for row_idx, row in enumerate(rows[:scan]):
        mapping: dict[int, str] = {}
        seen_fields: set[str] = set()
        for col_idx, cell in enumerate(row):
            field = index.get(normalise_header(cell))
            if field and field not in seen_fields:
                mapping[col_idx] = field
                seen_fields.add(field)
        score = len(mapping)
        if best is None or score > best[0]:
            best = (score, row_idx, mapping)
    if best is None or best[0] < 2:
        return None
    return best[1], best[2]


def parse_date(value: str | None) -> date | None:
    """Parse a date from common export formats; ``None`` when unparseable."""
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    # Drop a trailing time part: "2026-12-21 14:32:00" / "Dec 21, 2026 2:32 PM".
    text = re.sub(r"[T ]\d{1,2}:\d{2}(:\d{2})?\s*(AM|PM)?$", "", text, flags=re.I).strip()
    text = text.replace(",", "")
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_handling_days(value: str | None) -> int | None:
    """Parse handling time like ``2``, ``2 business days`` or ``Same day``."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    if "same" in text:
        return 0
    match = re.search(r"\d+", text)
    return int(match.group()) if match else None


def _read_rows(path: str | Path) -> list[list[str]]:
    # utf-8-sig strips the BOM Excel loves to add; newline="" is csv-correct.
    with open(path, newline="", encoding="utf-8-sig") as handle:
        return [row for row in csv.reader(handle)]


def _rows_to_records(rows: list[list[str]], aliases: dict[str, tuple[str, ...]],
                     required: tuple[str, ...], kind: str) -> tuple[list[dict], list[dict]]:
    """Convert raw CSV rows to record dicts plus a list of row errors."""
    found = find_header_row(rows, aliases)
    if found is None:
        raise ValueError(
            f"Could not find a header row in this {kind} CSV. Expected columns like: "
            + ", ".join(required) + " (aliases are accepted)."
        )
    header_idx, mapping = found
    missing = [f for f in required if f not in mapping.values()]
    if missing:
        raise ValueError(
            f"This {kind} CSV is missing required column(s): {', '.join(missing)}. "
            f"Found columns: {', '.join(sorted(set(mapping.values())))}."
        )
    records: list[dict] = []
    errors: list[dict] = []
    for offset, row in enumerate(rows[header_idx + 1:]):
        line_no = header_idx + offset + 2  # 1-based, header included
        if not any(cell.strip() for cell in row):
            continue  # blank separator row
        record: dict[str, str] = {}
        for col_idx, field in mapping.items():
            record[field] = row[col_idx].strip() if col_idx < len(row) else ""
        missing_values = [f for f in required if not record.get(f)]
        if missing_values:
            errors.append({"line": line_no,
                           "error": f"Missing value for: {', '.join(missing_values)}",
                           "row": record})
            continue
        record["_line"] = line_no
        records.append(record)
    return records, errors


def read_orders_csv(path: str | Path) -> tuple[list[dict], list[dict]]:
    """Read an orders CSV into normalised order dicts + row errors."""
    raw_records, errors = _rows_to_records(_read_rows(path), ORDER_ALIASES,
                                           ("order_id",), "orders")
    orders = []
    for rec in raw_records:
        sale = parse_date(rec.get("sale_date"))
        ship_by = parse_date(rec.get("ship_by_date"))
        if rec.get("sale_date") and sale is None:
            errors.append({"line": rec["_line"],
                           "error": f"Unparseable sale date: {rec['sale_date']!r}",
                           "row": rec})
        orders.append({
            "order_id": rec["order_id"],
            "item_number": rec.get("item_number", ""),
            "sku": rec.get("sku", ""),
            "title": rec.get("title", ""),
            "buyer": rec.get("buyer", ""),
            "sale_date": sale.isoformat() if sale else "",
            "handling_days": parse_handling_days(rec.get("handling_days")),
            "ship_by_date": ship_by.isoformat() if ship_by else "",
            "transaction_id": rec.get("transaction_id", ""),
        })
    return orders, errors


def read_tracking_csv(path: str | Path) -> tuple[list[dict], list[dict]]:
    """Read a supplier tracking CSV into normalised tracking dicts + errors."""
    raw_records, errors = _rows_to_records(
        _read_rows(path), TRACKING_ALIASES, ("order_id", "tracking_number"), "tracking")
    tracking = []
    for rec in raw_records:
        shipped = parse_date(rec.get("shipped_date"))
        uploaded = parse_date(rec.get("uploaded_date"))
        if rec.get("shipped_date") and shipped is None:
            errors.append({"line": rec["_line"],
                           "error": f"Unparseable shipped date: {rec['shipped_date']!r}",
                           "row": rec})
        tracking.append({
            "order_id": rec["order_id"],
            "tracking_number": rec["tracking_number"],
            "carrier_declared": rec.get("carrier_declared", ""),
            "shipped_date": shipped.isoformat() if shipped else "",
            "uploaded_date": uploaded.isoformat() if uploaded else "",
        })
    return tracking, errors


def order_key(order: dict) -> str:
    """Dedup identity for an order line (one order can hold several items)."""
    return "|".join([order.get("order_id", ""), order.get("item_number", ""),
                     order.get("transaction_id", "")])


def tracking_key(entry: dict) -> str:
    """Dedup identity for a tracking row: same order + same cleaned number."""
    from .validate import clean_tracking_number  # local import avoids a cycle
    return "|".join([entry.get("order_id", ""),
                     clean_tracking_number(entry.get("tracking_number", ""))])
