# Carrier format and check-digit notes

How Tracking Guard decides what a tracking number is, and how much to trust
each decision. The guiding rule: **enforce a check digit only where the
scheme is well documented; everywhere else report a confidence level.**

## Enforced check digits

### UPU S10 (international postal)

Shape: 2 letters + 9 digits + 2-letter country code, e.g. `LX123456785CN`.
The 9th digit is a check digit over the first 8 serial digits with weights
`8, 6, 4, 2, 3, 5, 9, 7`:

```
check = 11 - (weighted_sum mod 11)
if check == 10: check = 0
if check == 11: check = 5
```

The country code names the postal operator (GB = Royal Mail, CN = China
Post, US = USPS, ...). A checksum failure means a digit was mistyped, so
the number is invalid.

### UPS 1Z

Shape: `1Z` + 16 alphanumeric characters (18 total). The last character is
a check digit over the 15 characters after `1Z`. Letters map to digits
(A=2, B=3, ..., I=0, J=1, ... wrapping after 9); odd positions count once,
even positions twice; the check digit brings the total up to the next
multiple of 10. Example that passes: `1Z999AA10123456784` (UPS's own
documentation example). Watch for O/0 and I/1 confusion when re-copying.

### FedEx Express 12-digit

Weights `1, 3, 7` repeat from the rightmost of the first 11 digits; the
weighted sum mod 11, then mod 10, is the check digit. This scheme is
community-documented (open-source tracking libraries agree on it) rather
than officially published by FedEx, which the report wording reflects.

## Advisory checks (warn, never block)

- **FedEx Ground 15-digit**: GS1-style mod-10 (weights 3,1 from the right).
  Several Ground variants exist, so a failure only lowers confidence.
- **DHL Express 10-digit**: first 9 digits mod 7 should equal the last
  digit. Same reasoning: advisory only.

## Format-only detection

- **USPS**: 20-22 digits; known prefixes (9400, 9405, 9205, 9200, 9202,
  9274, 9361, 9374, 9114) give high confidence, other 20-22 digit numbers
  are probable USPS at medium confidence. A `420 + ZIP` routing prefix
  (30 or 34 digits total) is stripped to the 22-digit core for upload.
- **FedEx**: 20 digits and 22 digits starting `96` (Ground/SmartPost) are
  checked before USPS, whose 22-digit numbers start 91-94.
- **UPS numeric**: 26-digit and 9-digit forms are probable only; a 12-digit
  number is treated as FedEx unless the supplier declared UPS.
- **YunExpress** `YT` + digits, **Cainiao** `LP` + digits, **OnTrac**
  `C` + 14 digits, **LaserShip** `LX` + digits (when not S10-shaped),
  **Evri/Hermes** bare 16 digits or `H` + 15 digits (probable).
- **Amazon Logistics** `TBA` + 12 digits is a real format but a valid-
  tracking risk on eBay, so it is format-valid yet excluded from the
  upload file.

## Damage and placeholders (checked before carrier detection)

- **Scientific notation** (`9.40011E+21`): Excel converted the number to a
  float; the original digits are unrecoverable. Invalid, with instructions
  to re-export the column as Text.
- **Trailing `.0`**: same float conversion; digits may also be rounded, so
  deleting the `.0` is not safe. Invalid.
- **Placeholders**: `test`, `TBD`, all-same-digit, sequential
  `123456789...`, repeated patterns (`121212...`), and anything under 8
  characters. Invalid.

## What validation cannot do

A passing number is *shaped* like a real one. Validation cannot prove the
carrier scanned the parcel, that the number belongs to your buyer's parcel,
or that eBay will carrier-validate it. It exists to catch the preventable
failures — damaged, mistyped, duplicated, placeholder, wrong-carrier and
late numbers — before they cost valid-tracking rate.
