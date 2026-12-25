# Changelog

## 1.0.0 - 2026-12-25

- Initial release (Day 46 of the daily GitHub project series).
- Carrier detection and validation for USPS, UPS, FedEx, DHL, UPU S10
  postal, Royal Mail, China Post/Cainiao, YunExpress, Evri/Hermes, OnTrac,
  LaserShip and Amazon Logistics (TBA risk flag).
- Excel-damage (scientific notation, trailing `.0`) and placeholder
  detection.
- Orders + supplier tracking CSV import with header sniffing, column
  aliases, row-error reports and dedup.
- Matching and checks engine: duplicates, carrier mismatch, eBay
  6-per-order cap, business-day handling deadlines, valid-tracking rate
  projection against the 95% Top Rated threshold.
- eBay bulk tracking-upload CSV export with excluded-rows report.
- Dashboard, Markdown, JSON, CSV and self-contained HTML reports.
- Atomic JSON store with `.bak` backup and history.
- Demo data with generated sample outputs; 112 unit tests.
