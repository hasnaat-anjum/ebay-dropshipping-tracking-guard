"""eBay bulk tracking-upload CSV export, plus an excluded-rows report.

Only rows that are matched to an imported order, format-valid, eBay-ready
(not Amazon TBA), not a duplicate shared across orders, and within eBay's
6-tracking-numbers-per-order cap go into the upload file.  Everything else
- including orders with no tracking at all - lands in the excluded report
with the exact reason, so nothing silently disappears.

Tracking numbers are written as quoted text (``QUOTE_NONNUMERIC``) so a
spreadsheet can never reinterpret a 22-digit USPS number as a float and
destroy it with scientific notation on the way to eBay.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

from .checks import EBAY_TRACKING_CAP

UPLOAD_COLUMNS = [
    "Shipping Status", "Order Number", "Item Number", "Item Title",
    "Custom label (SKU)", "Transaction ID", "Shipping Carrier Used",
    "Tracking Number", "FeedbackType", "Feedback",
]

EXCLUDED_COLUMNS = ["Order Number", "Tracking Number", "Declared Carrier",
                    "Detected Carrier", "Reason"]


def build_upload_rows(orders: list[dict], check_result: dict) -> tuple[list[dict], list[dict]]:
    """Split validated tracking into (upload rows, excluded rows)."""
    orders_by_id: dict[str, dict] = {}
    for order in orders:
        orders_by_id.setdefault(order["order_id"], order)
    duplicates = set(check_result.get("duplicate_tracking_numbers", []))

    upload_rows: list[dict] = []
    excluded_rows: list[dict] = []
    exported_per_order: dict[str, int] = defaultdict(int)
    seen_upload_keys: set[tuple[str, str]] = set()

    for entry in check_result["validated_tracking"]:
        v = entry["validation"]
        order_id = entry["order_id"]
        order = orders_by_id.get(order_id)

        def exclude(reason: str) -> None:
            excluded_rows.append({
                "Order Number": order_id,
                "Tracking Number": v["cleaned"] or entry.get("tracking_number", ""),
                "Declared Carrier": entry.get("carrier_declared", ""),
                "Detected Carrier": v["carrier"],
                "Reason": reason,
            })

        if order is None:
            exclude("Order ID not found in imported orders - check for a typo or "
                    "import the missing orders file.")
            continue
        if not v["valid"]:
            exclude("Invalid tracking number: "
                    + (v["issues"][0] if v["issues"] else "unrecognised format."))
            continue
        if not v["ebay_ready"]:
            exclude("Amazon Logistics (TBA) number - may not carrier-validate on "
                    "eBay; excluded to protect the valid-tracking rate.")
            continue
        if v["cleaned"] in duplicates:
            exclude("Duplicate tracking number used on multiple orders - resolve "
                    "which order it belongs to before uploading.")
            continue
        key = (order_id, v["upload_number"])
        if key in seen_upload_keys:
            exclude("Same tracking number already exported for this order.")
            continue
        if exported_per_order[order_id] >= EBAY_TRACKING_CAP:
            exclude(f"Over eBay's {EBAY_TRACKING_CAP} tracking numbers per order cap.")
            continue

        seen_upload_keys.add(key)
        exported_per_order[order_id] += 1
        upload_rows.append({
            "Shipping Status": "Shipped",
            "Order Number": order_id,
            "Item Number": order.get("item_number", ""),
            "Item Title": order.get("title", ""),
            "Custom label (SKU)": order.get("sku", ""),
            "Transaction ID": order.get("transaction_id", ""),
            # Detected carrier wins over the supplier's declaration: uploading
            # under the wrong carrier is what fails validation.
            "Shipping Carrier Used": v["ebay_code"],
            "Tracking Number": v["upload_number"],
            "FeedbackType": "",
            "Feedback": "",
        })

    # Orders with no tracking row at all are excluded too, with the reason.
    tracked_order_ids = {e["order_id"] for e in check_result["validated_tracking"]}
    for order in orders:
        if order["order_id"] not in tracked_order_ids:
            excluded_rows.append({
                "Order Number": order["order_id"],
                "Tracking Number": "",
                "Declared Carrier": "",
                "Detected Carrier": "",
                "Reason": "No tracking number supplied for this order yet.",
            })

    return upload_rows, excluded_rows


def write_upload_csv(rows: list[dict], path: str | Path) -> Path:
    """Write the eBay bulk-upload file with tracking numbers as quoted text."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=UPLOAD_COLUMNS,
                                quoting=csv.QUOTE_NONNUMERIC)
        writer.writeheader()
        writer.writerows(rows)
    return path


def write_excluded_csv(rows: list[dict], path: str | Path) -> Path:
    """Write the excluded-rows report (also quote-safe for tracking numbers)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=EXCLUDED_COLUMNS,
                                quoting=csv.QUOTE_NONNUMERIC)
        writer.writeheader()
        writer.writerows(rows)
    return path
