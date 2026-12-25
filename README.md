# eBay Dropshipping Tracking Guard

Validate supplier tracking numbers **before** you upload them to eBay — and
protect the valid-tracking rate your Top Rated status depends on.

Day 46 of my daily GitHub project series (eBay Dropshipping).

## What it does

eBay dropshippers lose Top Rated status quietly: a supplier sends tracking in
a spreadsheet, Excel turns a 22-digit USPS number into `9.40011E+21`, the same
number gets pasted onto two orders, an Amazon `TBA...` number never
carrier-validates, or tracking goes up a day after the handling deadline.
eBay counts valid tracking uploaded within handling time, and the Top Rated
bar is **95%** — a handful of bad uploads can sink a small seller.

Tracking Guard is a local, offline checker that sits between the supplier
sheet and eBay:

1. **Validates every tracking number** — carrier detection, real check-digit
   validation where the format has one (UPU S10, UPS 1Z, FedEx Express),
   Excel-damage detection (scientific notation, trailing `.0`), and
   placeholder detection (`123456789012`, `0000000000`, `test`).
2. **Matches tracking to orders** and flags duplicates across orders,
   carrier mismatches, unmatched rows, missing tracking, more than eBay's
   6 tracking numbers per order, and Amazon TBA risk.
3. **Checks handling deadlines** with proper business-day maths and tells
   you which orders are on time, late, at risk, or already failed.
4. **Projects your valid-tracking rate** against the 95% threshold: current
   rate, how many more valid uploads you need, and best/worst case if
   pending orders succeed or fail.
5. **Builds the eBay bulk tracking-upload CSV** with only the safe rows —
   tracking numbers written as quoted text so Excel can never mangle them —
   plus an excluded-rows report explaining every row left out.

## Who it benefits

- eBay dropshippers who get tracking from suppliers in CSV/spreadsheets and
  don't want to pay for AutoDS/Easync/Yaballe just to sync tracking.
- Small sellers close to the 95% valid-tracking threshold, where every
  upload matters.
- Virtual assistants managing tracking uploads for seller clients.

## The problem / gap

Tracking sync is locked inside paid SaaS tools. Free tracking checkers tell
you what a number *might* be, but they don't validate check digits, don't
catch Excel-damaged numbers, don't match numbers against your orders and
handling deadlines, and don't build the eBay upload file. This tool does all
of that locally, free, with no account and no data leaving your machine.

## Features

- Carrier detection + validation: USPS (incl. `420+ZIP` routing prefix),
  UPS 1Z with check digit, FedEx 12/15/20/22, DHL 10/11, UPU S10 with
  checksum, Royal Mail, China Post/Cainiao, YunExpress, Evri/Hermes,
  OnTrac, LaserShip, and Amazon Logistics TBA flagged as an eBay risk.
- Honest confidence levels (high/medium/low) — format matching is never
  dressed up as certainty, and advisory checks are labelled advisory.
- CSV import with header sniffing (title/blank rows above the header are
  fine), column-alias matching, per-row error reports, and dedup on
  re-import.
- Severity-ranked alerts (critical/warning/info), each with the exact fix.
- Reports: terminal dashboard, Markdown, JSON, CSV, and a self-contained
  HTML report (inline CSS, no JavaScript, no external assets).
- Atomic JSON store with `.bak` backup and an import/check history.
- Python 3 standard library only — nothing to install.

## Quick start

```bash
git clone https://github.com/hasnaat-anjum/ebay-dropshipping-tracking-guard.git
cd ebay-dropshipping-tracking-guard

# See it work on the bundled demo data (fixed snapshot, reproducible numbers)
python3 tracking_guard.py demo

# Validate one number
python3 tracking_guard.py validate 1Z999AA10123456784
python3 tracking_guard.py validate 9.40011E+21        # Excel damage, exit code 2
```

## CLI usage

```bash
# 1. Import your eBay orders export and the supplier tracking sheet
python3 tracking_guard.py import-orders orders.csv
python3 tracking_guard.py import-tracking supplier-tracking.csv

# 2. Run all checks (dashboard + alerts + valid-rate projection)
python3 tracking_guard.py check
python3 tracking_guard.py dashboard --today 2026-12-25   # check as of a date

# 3. Build the eBay bulk-upload file + excluded-rows report
python3 tracking_guard.py export-upload --output ebay-tracking-upload.csv \
                                       --excluded excluded-rows.csv

# 4. Reports
python3 tracking_guard.py report --format html --output report.html
python3 tracking_guard.py report --format markdown
python3 tracking_guard.py report --format json
python3 tracking_guard.py report --format csv

# Reference
python3 tracking_guard.py carriers
python3 tracking_guard.py validate LX123456785CN --carrier "China Post"
```

State lives in `tracking-guard-store.json` (override with `--store`).
Re-importing the same file adds nothing twice. Exit codes: `0` success
(for `validate`: the number is valid), `1` usage/IO error, `2` `validate`
found the number invalid.

### Input CSV columns (aliases accepted)

Orders: `Order Number`, `Item Number`, `Custom label (SKU)`, `Item Title`,
`Buyer`, `Sale Date`, `Handling Days`, `Ship By Date`, `Transaction ID`
(only the order number is required; deadlines need a sale date + handling
days, or an explicit ship-by date).

Supplier tracking: `Order ID`, `Tracking Number`, `Carrier`, `Shipped Date`
(optional `Uploaded Date`). Common spellings of every column are accepted,
and title/blank rows above the header are skipped automatically.

## How the eBay upload file is used

`export-upload` writes the standard bulk tracking-upload columns:

```
Shipping Status, Order Number, Item Number, Item Title, Custom label (SKU),
Transaction ID, Shipping Carrier Used, Tracking Number, FeedbackType, Feedback
```

Only matched, format-valid, eBay-ready rows are included: Amazon TBA
numbers, duplicates shared across orders, invalid/damaged numbers,
unmatched order IDs, and rows over eBay's 6-per-order cap are excluded and
listed in `excluded-rows.csv` with the reason. The carrier written is the
**detected** carrier, not the supplier's declaration, because uploading
under the wrong carrier is what fails validation. Upload the file through
eBay's bulk upload / file exchange flow for tracking, then work through the
excluded report with your supplier.

## Supported carriers

| Carrier | Format | Check digit | eBay code |
|---|---|---|---|
| USPS | 20-22 digits (known prefixes), `420+ZIP` routing, S10 ending US | format only | USPS |
| UPS | `1Z` + 16 alphanumeric; numeric 9/12/26 probable | mod-10 enforced (1Z) | UPS |
| FedEx | 12 (Express), 15 (Ground), 20, 22 starting 96 | 12-digit 1-3-7 mod 11 enforced; 15-digit advisory | FedEx |
| DHL | 10-11 digits | 10-digit mod-7 advisory | DHL |
| Postal (UPU S10) | 2 letters + 9 digits + country code | S10 checksum enforced | Other / USPS / Royal Mail |
| Royal Mail | S10 ending GB | S10 checksum enforced | Royal Mail |
| China Post / Cainiao | S10 ending CN, or `LP` + digits | S10 where applicable | Other |
| YunExpress | `YT` + 13-18 digits | format only | Other |
| Amazon Logistics | `TBA` + 12 digits | flagged as eBay risk | Other (excluded) |
| Evri / Hermes | 16 digits, or `H` + 15 digits | format only (probable) | Other |
| OnTrac | `C` + 14 digits | format only | Other |
| LaserShip | `LX` + 8-14 digits | format only | Other |

Format notes and checksum details: [docs/carrier-formats.md](docs/carrier-formats.md).

## Demo walkthrough

The bundled demo (`examples/`) is deliberately dirty data: 14 orders, one of
each classic failure. Running `python3 tracking_guard.py demo` checks it as
of 2026-12-25 and always prints the same numbers:

- **14 orders, 13 tracking rows** (12 matched, 1 unmatched), 2 orders
  missing tracking.
- **6 orders** have valid tracking on time, **2 pending**, **6 failed** →
  valid-tracking rate **42.9%** (6/14) against the 95% threshold.
- **8 more** valid uploads would be needed to reach 95% of 14
  (⌈0.95 × 14⌉ − 6 = 8) — not reachable from the 2 pending orders, so the
  projected rate is **57.1% best / 42.9% worst**.
- **9 alerts: 4 critical, 4 warning, 1 info** — a duplicate number on two
  orders, one Excel scientific-notation number, one placeholder, one
  overdue missing tracking (critical); an Amazon TBA number, a carrier
  mismatch, one late upload, one unmatched row (warning); one order still
  inside its handling window (info).
- Export produces **7 upload rows** and **8 excluded rows** with reasons.

Sample outputs generated by the tool itself live in `examples/`:
`sample-dashboard.txt`, `ebay-tracking-upload.csv`, `excluded-rows.csv`,
`report.md`, `report.html`.

### How the rate is calculated

An order counts when it has an eBay-ready tracking number (format-valid, not
Amazon TBA, not a shared duplicate) shipped/uploaded on or before its
handling deadline (sale date + handling business days, weekends skipped, or
the explicit ship-by date). Pending orders can still count (deadline today
or later); failed orders cannot. Rate = counting ÷ total orders in the set.

## Project structure

```
ebay-dropshipping-tracking-guard/
├── tracking_guard.py            # entry point
├── ebay_tracking_guard/
│   ├── carriers.py              # format knowledge + check-digit algorithms
│   ├── validate.py              # cleaning, Excel damage, placeholders, verdicts
│   ├── importer.py              # CSV header sniffing, aliases, row errors
│   ├── checks.py                # matching, alerts, deadlines, rate maths
│   ├── export.py                # eBay upload CSV + excluded report
│   ├── report.py                # dashboard / Markdown / JSON / CSV / HTML
│   ├── store.py                 # atomic JSON store with .bak + history
│   └── cli.py                   # argparse subcommands
├── examples/                    # demo CSVs + generated sample outputs
├── tests/                       # 112 unittest tests
└── docs/carrier-formats.md      # format & checksum notes
```

## Technologies

Python 3.10+ standard library only (`argparse`, `csv`, `json`, `datetime`,
`re`, `html`). No dependencies, no network calls, no account.

## Tests

```bash
python3 -m unittest discover
# Ran 112 tests ... OK
```

The suite covers S10/UPS/FedEx checksum maths (including the S10 10→0 and
11→5 edge cases), every carrier format, Excel damage, placeholders, header
sniffing and aliases, matching/duplicates/deadlines, valid-rate maths,
upload contents and exclusions, store atomicity/backup/recovery, and CLI
smoke tests including the demo's headline numbers.

## Limitations

- Format validation cannot guarantee a carrier has scanned the parcel, that
  the number belongs to your buyer's parcel, or that eBay will validate it.
  It catches numbers that are *shaped* wrong, damaged, duplicated, late, or
  uploaded under the wrong carrier — the preventable failures.
- Some formats overlap between carriers (a bare 12 or 16 digits, for
  example). Those are reported as probable with a confidence level; confirm
  with the supplier when in doubt.
- Check-digit schemes for FedEx Express are community-documented, not
  officially published by the carrier.
- eBay policies and upload templates change. Always check the current eBay
  valid-tracking and Top Rated requirements for your marketplace before
  relying on the 95% threshold or the upload columns.

## License

MIT — see [LICENSE](LICENSE). Built by
[Hasnaat Anjum](https://www.linkedin.com/in/hasnaat-anjum).
