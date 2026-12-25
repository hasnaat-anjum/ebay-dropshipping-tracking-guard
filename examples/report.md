# eBay Dropshipping Tracking Guard - report

Checked on 2026-12-25.

## Headline numbers

| Metric | Value |
|---|---|
| Orders checked | 14 |
| Tracking rows | 13 (12 matched, 1 unmatched) |
| Orders missing tracking | 2 |
| Valid tracking on time | 6 orders |
| Pending (can still count) | 2 orders |
| Failed (can no longer count) | 6 orders |
| Valid-tracking rate | 42.9% (Top Rated threshold 95%) |
| More valid uploads needed | 8 - not reachable from pending orders in this set |
| Projected rate (best / worst) | 57.1% / 42.9% |
| Alerts | 4 critical, 4 warning, 1 info |

## Alerts

- **CRITICAL** Tracking number 9205590164917312754098 is used on 2 orders (1008, 1009). eBay treats a reused number as invalid tracking for every order after the first.
  - Fix: Ask the supplier which order this number really belongs to and get a separate tracking number for each other order. Do not upload it twice.
- **CRITICAL** Order 1006: '9.40011E+21' is Excel scientific notation: the spreadsheet converted the tracking number to a number and the original digits are lost. This cannot be recovered - re-export the supplier file with the tracking column formatted as Text, or ask the supplier for the number again.
  - Fix: Get a corrected tracking number from the supplier; do not upload this one.
- **CRITICAL** Order 1013: Sequential digits (123456789...) - a placeholder, not a real number. Ask the supplier for the real tracking number.
  - Fix: Get a corrected tracking number from the supplier; do not upload this one.
- **CRITICAL** Order 1011 has no tracking and its handling deadline was 2026-12-23.
  - Fix: Upload valid tracking immediately if the parcel shipped; if it has not shipped, message the buyer before eBay penalises the order.
- **WARNING** Order 1007: Amazon Logistics number TBA123456789012 may not carrier-validate on eBay and may not count toward your valid-tracking rate.
  - Fix: Ask the supplier to ship with USPS/UPS/FedEx, or upload a carrier number for the final-mile leg if one exists.
- **WARNING** Order 1010: supplier declared USPS but 1Z6R7T220421987650 is shaped like UPS. Uploading under the wrong carrier can fail validation.
  - Fix: Upload it as UPS, or confirm the carrier with the supplier.
- **WARNING** Order 1012: valid tracking 9405511899562847391024 was shipped/uploaded 2026-12-24, after the handling deadline 2026-12-22. It will not count toward the valid-tracking rate.
  - Fix: Still upload it (buyers need tracking), and shorten handling time or chase this supplier earlier next time.
- **WARNING** Tracking 9374889674091234567812 references order 9999, which is not in the imported orders.
  - Fix: Check for a typo in the order ID, or import the orders file that contains this order before uploading.
- **INFO** Order 1014 has no tracking yet (deadline 2026-12-28).
  - Fix: Upload tracking as soon as the supplier ships.

## Orders

| Order | Status | Deadline | Tracking |
|---|---|---|---|
| 1001 | valid_on_time | 2026-12-23 | 9400111899562847391057 |
| 1002 | valid_on_time | 2026-12-23 | 1Z8A2F419031234564 |
| 1003 | valid_on_time | 2026-12-24 | 784512963042 |
| 1004 | valid_on_time | 2026-12-24 | LX123456785CN |
| 1005 | valid_on_time | 2026-12-25 | RR876543216GB |
| 1006 | failed | 2026-12-23 | 9.40011E+21 |
| 1007 | failed | 2026-12-24 | TBA123456789012 |
| 1008 | failed | 2026-12-23 | 9205590164917312754098 |
| 1009 | failed | 2026-12-23 | 9205590164917312754098 |
| 1010 | valid_on_time | 2026-12-24 | 1Z6R7T220421987650 |
| 1011 | failed | 2026-12-23 | - |
| 1012 | failed | 2026-12-22 | 9405511899562847391024 |
| 1013 | pending | 2026-12-25 | 123456789012 |
| 1014 | pending | 2026-12-28 | - |
