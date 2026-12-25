"""The checks engine: matching, alerts, deadlines and valid-rate maths.

Definitions used throughout (also stated in the README so the numbers are
never a black box):

* An order **counts** toward the valid-tracking rate when it has at least
  one eBay-ready tracking number (format-valid, not Amazon TBA, not a
  duplicate shared with another order) whose shipped/uploaded date is on
  or before the handling deadline.  With no shipped date we assume upload
  happens today.
* **Pending** orders do not count yet but still could: their deadline is
  today or later (a bad number can still be replaced, a missing one added).
* **Failed** orders can no longer count in this set: deadline passed
  without an on-time valid upload, or the only valid upload was late.
* Rate = counting / total orders.  Needed = orders required to reach the
  threshold (95% for Top Rated) minus counting.  Projected best/worst
  assume every pending order succeeds / fails.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta

from .importer import parse_date
from .validate import _families_compatible, validate_tracking_number
from . import carriers

EBAY_TRACKING_CAP = 6          # eBay allows at most 6 tracking numbers per order
TOP_RATED_THRESHOLD = 95.0     # % valid tracking uploaded within handling time
SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


def add_business_days(start: date, days: int) -> date:
    """``start`` plus ``days`` business days (weekends skipped).

    Handling time 0 = same day (even at a weekend, the seller promised
    same-day dispatch).  1 business day from Friday is Monday.
    """
    if days <= 0:
        return start
    current = start
    remaining = days
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:  # Mon=0 .. Fri=4
            remaining -= 1
    return current


def handling_deadline(order: dict) -> date | None:
    """Ship-by deadline: explicit ship-by date wins, else sale + handling."""
    ship_by = parse_date(order.get("ship_by_date"))
    if ship_by:
        return ship_by
    sale = parse_date(order.get("sale_date"))
    handling = order.get("handling_days")
    if sale is not None and handling is not None:
        return add_business_days(sale, int(handling))
    return None


def _alert(severity: str, code: str, message: str, fix: str,
           order_id: str = "", tracking_number: str = "") -> dict:
    return {"severity": severity, "code": code, "order_id": order_id,
            "tracking_number": tracking_number, "message": message, "fix": fix}


def run_checks(orders: list[dict], tracking: list[dict],
               today: date | None = None,
               threshold: float = TOP_RATED_THRESHOLD) -> dict:
    """Run every check and return a JSON-serialisable result dict."""
    today = today or date.today()
    alerts: list[dict] = []

    # --- validate every tracking row once -----------------------------------
    validated: list[dict] = []
    for entry in tracking:
        result = validate_tracking_number(entry.get("tracking_number", ""),
                                          entry.get("carrier_declared") or None)
        validated.append({**entry, "validation": result.to_dict()})

    # --- duplicate tracking numbers across different orders -------------------
    by_cleaned: dict[str, set[str]] = defaultdict(set)
    for entry in validated:
        cleaned = entry["validation"]["cleaned"]
        if cleaned:
            by_cleaned[cleaned].add(entry["order_id"])
    duplicate_numbers = {num for num, order_ids in by_cleaned.items() if len(order_ids) > 1}
    for number in sorted(duplicate_numbers):
        order_ids = sorted(by_cleaned[number])
        alerts.append(_alert(
            "critical", "duplicate_tracking",
            f"Tracking number {number} is used on {len(order_ids)} orders "
            f"({', '.join(order_ids)}). eBay treats a reused number as invalid "
            "tracking for every order after the first.",
            "Ask the supplier which order this number really belongs to and get a "
            "separate tracking number for each other order. Do not upload it twice.",
            order_id=", ".join(order_ids), tracking_number=number))

    # --- match tracking to orders ----------------------------------------------
    order_ids = {o["order_id"] for o in orders}
    tracking_by_order: dict[str, list[dict]] = defaultdict(list)
    unmatched: list[dict] = []
    for entry in validated:
        if entry["order_id"] in order_ids:
            tracking_by_order[entry["order_id"]].append(entry)
        else:
            unmatched.append(entry)
            alerts.append(_alert(
                "warning", "unmatched_tracking",
                f"Tracking {entry['validation']['cleaned']} references order "
                f"{entry['order_id']}, which is not in the imported orders.",
                "Check for a typo in the order ID, or import the orders file that "
                "contains this order before uploading.",
                order_id=entry["order_id"],
                tracking_number=entry["validation"]["cleaned"]))

    # --- per-tracking-row alerts --------------------------------------------------
    for entry in validated:
        v = entry["validation"]
        order_id = entry["order_id"]
        if not v["valid"]:
            alerts.append(_alert(
                "critical", "invalid_tracking",
                f"Order {order_id}: {v['issues'][0] if v['issues'] else 'invalid tracking number.'}",
                "Get a corrected tracking number from the supplier; do not upload this one.",
                order_id=order_id, tracking_number=v["cleaned"]))
        elif v["family"] == "Amazon Logistics":
            alerts.append(_alert(
                "warning", "amazon_tba_risk",
                f"Order {order_id}: Amazon Logistics number {v['cleaned']} may not "
                "carrier-validate on eBay and may not count toward your valid-tracking rate.",
                "Ask the supplier to ship with USPS/UPS/FedEx, or upload a carrier "
                "number for the final-mile leg if one exists.",
                order_id=order_id, tracking_number=v["cleaned"]))
        declared_family = carriers.normalise_carrier_name(entry.get("carrier_declared"))
        if declared_family and v["valid"] and v["family"] != "Unknown" \
                and not _families_compatible(declared_family, v["family"]):
            alerts.append(_alert(
                "warning", "carrier_mismatch",
                f"Order {order_id}: supplier declared {entry['carrier_declared']} but "
                f"{v['cleaned']} is shaped like {v['carrier']}. Uploading under the "
                "wrong carrier can fail validation.",
                f"Upload it as {v['ebay_code']}, or confirm the carrier with the supplier.",
                order_id=order_id, tracking_number=v["cleaned"]))

    # --- per-order status ------------------------------------------------------------
    order_results: list[dict] = []
    counting = pending = failed = 0
    for order in orders:
        order_id = order["order_id"]
        entries = tracking_by_order.get(order_id, [])
        deadline = handling_deadline(order)

        if len(entries) > EBAY_TRACKING_CAP:
            alerts.append(_alert(
                "critical", "too_many_tracking",
                f"Order {order_id} has {len(entries)} tracking numbers; eBay accepts "
                f"at most {EBAY_TRACKING_CAP} per order.",
                "Keep the 6 real parcel numbers and remove duplicates/references "
                "before uploading.",
                order_id=order_id))

        # An entry can count for the rate when it is eBay-ready, not a shared
        # duplicate, and was shipped/uploaded by the deadline.
        best_entry = None
        late_valid_entry = None
        for entry in entries:
            v = entry["validation"]
            if not v["ebay_ready"] or v["cleaned"] in duplicate_numbers:
                continue
            shipped = parse_date(entry.get("uploaded_date")) \
                or parse_date(entry.get("shipped_date")) or today
            if deadline is None or shipped <= deadline:
                best_entry = entry
                break
            late_valid_entry = late_valid_entry or entry

        if best_entry is not None:
            status = "valid_on_time"
            counting += 1
        elif deadline is not None and deadline >= today:
            status = "pending"
            pending += 1
        else:
            status = "failed"
            failed += 1

        # Missing / late / at-risk alerts.
        if not entries:
            if deadline is not None and deadline < today:
                alerts.append(_alert(
                    "critical", "missing_tracking_overdue",
                    f"Order {order_id} has no tracking and its handling deadline "
                    f"was {deadline.isoformat()}.",
                    "Upload valid tracking immediately if the parcel shipped; if it "
                    "has not shipped, message the buyer before eBay penalises the order.",
                    order_id=order_id))
            elif deadline is not None and deadline <= today + timedelta(days=1):
                when = "today" if deadline == today else "tomorrow"
                alerts.append(_alert(
                    "warning", "missing_tracking_at_risk",
                    f"Order {order_id} has no tracking and its handling deadline is "
                    f"{when} ({deadline.isoformat()}).",
                    "Chase the supplier now and upload tracking before the deadline.",
                    order_id=order_id))
            else:
                alerts.append(_alert(
                    "info", "missing_tracking",
                    f"Order {order_id} has no tracking yet"
                    + (f" (deadline {deadline.isoformat()})." if deadline else "."),
                    "Upload tracking as soon as the supplier ships.",
                    order_id=order_id))
        elif late_valid_entry is not None and best_entry is None:
            shipped = parse_date(late_valid_entry.get("uploaded_date")) \
                or parse_date(late_valid_entry.get("shipped_date"))
            alerts.append(_alert(
                "warning", "late_upload",
                f"Order {order_id}: valid tracking "
                f"{late_valid_entry['validation']['cleaned']} was shipped/uploaded "
                f"{shipped.isoformat() if shipped else 'late'}, after the handling "
                f"deadline {deadline.isoformat() if deadline else ''}. It will not "
                "count toward the valid-tracking rate.",
                "Still upload it (buyers need tracking), and shorten handling time "
                "or chase this supplier earlier next time.",
                order_id=order_id,
                tracking_number=late_valid_entry["validation"]["cleaned"]))

        order_results.append({
            "order_id": order_id,
            "title": order.get("title", ""),
            "deadline": deadline.isoformat() if deadline else "",
            "tracking_count": len(entries),
            "status": status,
            "tracking": [e["validation"]["cleaned"] for e in entries],
        })

    # --- valid-rate maths --------------------------------------------------------------
    total = len(orders)
    rate = (100.0 * counting / total) if total else 0.0
    required = math.ceil(threshold / 100.0 * total) if total else 0
    needed = max(0, required - counting)
    projected_best = (100.0 * (counting + pending) / total) if total else 0.0
    projected_worst = rate

    alerts.sort(key=lambda a: (SEVERITY_ORDER[a["severity"]], a["code"], a["order_id"]))
    severity_counts = {sev: sum(1 for a in alerts if a["severity"] == sev)
                       for sev in ("critical", "warning", "info")}

    return {
        "today": today.isoformat(),
        "threshold_percent": threshold,
        "total_orders": total,
        "tracking_rows": len(tracking),
        "matched_tracking_rows": len(tracking) - len(unmatched),
        "unmatched_tracking_rows": len(unmatched),
        "orders_missing_tracking": sum(1 for o in orders
                                       if not tracking_by_order.get(o["order_id"])),
        "duplicate_tracking_numbers": sorted(duplicate_numbers),
        "valid_on_time_orders": counting,
        "pending_orders": pending,
        "failed_orders": failed,
        "valid_tracking_rate_percent": round(rate, 1),
        "orders_needed_for_threshold": needed,
        "threshold_reachable": needed <= pending,
        "projected_best_percent": round(projected_best, 1),
        "projected_worst_percent": round(projected_worst, 1),
        "alert_counts": severity_counts,
        "alerts": alerts,
        "orders": order_results,
        "validated_tracking": validated,
    }
