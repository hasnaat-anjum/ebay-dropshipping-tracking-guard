"""Carrier format knowledge: checksums, detection patterns and eBay codes.

This module is deliberately honest about certainty.  Two formats carry a
well-documented check digit that we enforce (UPU S10 and UPS 1Z) plus the
community-documented FedEx Express 12-digit scheme.  Everything else is
format matching, and the returned ``confidence`` says so.  A format match
can never prove a carrier has scanned a parcel; it only proves the number
is *shaped* like a real one, which is exactly the check that protects a
seller's valid-tracking rate before upload.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Carrier metadata shown by the ``carriers`` CLI command and the README table.
# ---------------------------------------------------------------------------

CARRIER_FORMATS: list[dict[str, str]] = [
    {"carrier": "USPS", "format": "20-22 digits (known prefixes 9400/9405/9205/9200/9202/9274/9361/9374/9114), 420+ZIP routing prefix, or S10 ending US",
     "check_digit": "format only", "ebay_code": "USPS"},
    {"carrier": "UPS", "format": "1Z + 16 alphanumeric (18 total); numeric 9/12/26-digit forms are probable only",
     "check_digit": "mod-10 enforced (1Z)", "ebay_code": "UPS"},
    {"carrier": "FedEx", "format": "12 digits (Express), 15 digits (Ground), 20 digits, 22 digits starting 96 (Ground/SmartPost)",
     "check_digit": "12-digit weights 1-3-7 mod 11 enforced; 15-digit mod-10 advisory", "ebay_code": "FedEx"},
    {"carrier": "DHL", "format": "10-11 digits", "check_digit": "10-digit mod-7 advisory", "ebay_code": "DHL"},
    {"carrier": "Postal (UPU S10)", "format": "2 letters + 9 digits + 2-letter country code, e.g. LX123456785CN",
     "check_digit": "S10 checksum enforced", "ebay_code": "Other (USPS for US, Royal Mail for GB)"},
    {"carrier": "Royal Mail", "format": "S10 ending GB", "check_digit": "S10 checksum enforced", "ebay_code": "Royal Mail"},
    {"carrier": "China Post / Cainiao", "format": "S10 ending CN, or Cainiao LP + 12-16 digits",
     "check_digit": "S10 checksum enforced where S10", "ebay_code": "Other"},
    {"carrier": "YunExpress", "format": "YT + 13-18 digits", "check_digit": "format only", "ebay_code": "Other"},
    {"carrier": "Amazon Logistics", "format": "TBA + 12 digits", "check_digit": "format only - flagged as eBay risk",
     "ebay_code": "Other (not recommended)"},
    {"carrier": "Evri / Hermes", "format": "16 digits, or H + 15 digits", "check_digit": "format only (probable)",
     "ebay_code": "Other"},
    {"carrier": "OnTrac", "format": "C + 14 digits", "check_digit": "format only", "ebay_code": "Other"},
    {"carrier": "LaserShip", "format": "LX + 8-14 digits (not S10-shaped)", "check_digit": "format only",
     "ebay_code": "Other"},
]

# Aliases a seller might type in a supplier sheet, mapped to a canonical
# family name used for declared-vs-detected mismatch checks.
CARRIER_ALIASES: dict[str, str] = {
    "usps": "USPS", "united states postal service": "USPS", "us postal": "USPS",
    "ups": "UPS", "united parcel service": "UPS",
    "fedex": "FedEx", "fed ex": "FedEx", "federal express": "FedEx",
    "dhl": "DHL", "dhl express": "DHL", "dhl ecommerce": "DHL", "dhl e-commerce": "DHL",
    "royal mail": "Royal Mail", "royalmail": "Royal Mail",
    "evri": "Evri", "hermes": "Evri", "myhermes": "Evri",
    "ontrac": "OnTrac", "on trac": "OnTrac",
    "lasership": "LaserShip", "laser ship": "LaserShip",
    "yunexpress": "YunExpress", "yun express": "YunExpress", "yt": "YunExpress",
    "cainiao": "Cainiao", "china post": "China Post", "chinapost": "China Post",
    "amazon": "Amazon Logistics", "amazon logistics": "Amazon Logistics",
    "tba": "Amazon Logistics", "amzl": "Amazon Logistics",
    "postal": "Postal (S10)", "s10": "Postal (S10)", "upu": "Postal (S10)",
    "other": "Other",
}


def normalise_carrier_name(name: str | None) -> str | None:
    """Map a free-text carrier name to its canonical family, or ``None``."""
    if not name:
        return None
    key = re.sub(r"[^a-z ]", " ", name.strip().lower())
    key = re.sub(r"\s+", " ", key).strip()
    if key in CARRIER_ALIASES:
        return CARRIER_ALIASES[key]
    # e.g. "UPS Ground", "FedEx SmartPost", "USPS Priority Mail"
    for alias, canonical in CARRIER_ALIASES.items():
        if key.startswith(alias + " "):
            return canonical
    return None


# ---------------------------------------------------------------------------
# Check-digit algorithms
# ---------------------------------------------------------------------------

S10_WEIGHTS = (8, 6, 4, 2, 3, 5, 9, 7)


def s10_check_digit(serial8: str) -> int:
    """UPU S10 check digit for the first 8 digits of the 9-digit serial.

    check = 11 - (weighted sum mod 11), with 10 -> 0 and 11 -> 5.
    """
    total = sum(int(d) * w for d, w in zip(serial8, S10_WEIGHTS))
    check = 11 - (total % 11)
    if check == 10:
        return 0
    if check == 11:
        return 5
    return check


def s10_is_valid(number: str) -> bool:
    """True when a 13-character S10 number passes its checksum."""
    if not re.fullmatch(r"[A-Z]{2}\d{9}[A-Z]{2}", number):
        return False
    return s10_check_digit(number[2:10]) == int(number[10])


def ups_check_digit(body15: str) -> int:
    """UPS 1Z check digit over the 15 characters after the ``1Z`` prefix.

    Letters map A=2, B=3, ... wrapping after 9 (I=0, J=1, ...).  Odd
    positions (1-based within the body) count once, even positions twice;
    the check digit brings the total up to the next multiple of 10.
    """
    total = 0
    for i, ch in enumerate(body15):
        value = int(ch) if ch.isdigit() else ((ord(ch) - 65) % 10 + 2) % 10
        total += value if i % 2 == 0 else value * 2
    return (10 - (total % 10)) % 10


def ups_is_valid(number: str) -> bool:
    if not re.fullmatch(r"1Z[0-9A-Z]{15}\d", number):
        return False
    return ups_check_digit(number[2:17]) == int(number[17])


def fedex12_check_digit(body11: str) -> int:
    """FedEx Express 12-digit check digit.

    Weights 1, 3, 7 repeat from the rightmost of the first 11 digits;
    the weighted sum mod 11, then mod 10 (so a residue of 10 becomes 0),
    is the check digit.  This is the community-documented scheme used by
    open-source tracking libraries; FedEx does not publish it officially.
    """
    weights = (1, 3, 7)
    total = sum(int(d) * weights[i % 3] for i, d in enumerate(reversed(body11)))
    return (total % 11) % 10


def fedex12_is_valid(number: str) -> bool:
    if not re.fullmatch(r"\d{12}", number):
        return False
    return fedex12_check_digit(number[:11]) == int(number[11])


def gs1_mod10_is_valid(number: str) -> bool:
    """GS1-style mod-10 check (weights 3,1 from the right, excluding check).

    Used as an *advisory* signal for FedEx Ground 15-digit numbers: a pass
    raises confidence, a fail only adds a warning, because several Ground
    variants exist and we will not claim certainty we do not have.
    """
    if not number.isdigit() or len(number) < 2:
        return False
    total = 0
    for i, d in enumerate(reversed(number[:-1])):
        total += int(d) * (3 if i % 2 == 0 else 1)
    return (10 - (total % 10)) % 10 == int(number[-1])


def dhl10_is_valid(number: str) -> bool:
    """DHL Express 10-digit advisory check: first 9 digits mod 7 = last."""
    if not re.fullmatch(r"\d{10}", number):
        return False
    return int(number[:9]) % 7 == int(number[9])


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

@dataclass
class Detection:
    """What format detection concluded about a cleaned tracking number."""

    carrier: str = "Unknown"
    family: str = "Unknown"          # canonical family for mismatch checks
    format_name: str = "unrecognised"
    confidence: str = "low"          # high | medium | low
    ebay_code: str = "Other"
    checksum: str = "not_applicable"  # pass | fail | advisory_pass | advisory_fail | not_applicable
    checksum_enforced: bool = False
    recognised: bool = False
    upload_number: str = ""          # number to put in the eBay file (may strip 420+ZIP)
    warnings: list[str] = field(default_factory=list)


USPS_PREFIXES = ("9400", "9405", "9205", "9200", "9202", "9274", "9361", "9374", "9114")
S10_COUNTRY_CARRIERS = {
    "US": ("USPS", "USPS", "USPS"),
    "GB": ("Royal Mail", "Royal Mail", "Royal Mail"),
    "CN": ("China Post", "China Post", "Other"),
    "DE": ("Deutsche Post", "Postal (S10)", "Other"),
    "CA": ("Canada Post", "Postal (S10)", "Other"),
    "AU": ("Australia Post", "Postal (S10)", "Other"),
    "PK": ("Pakistan Post", "Postal (S10)", "Other"),
    "IN": ("India Post", "Postal (S10)", "Other"),
}


def detect(cleaned: str, declared_family: str | None = None) -> Detection:
    """Detect the carrier/format of an already-cleaned tracking number.

    ``declared_family`` (from the supplier sheet) only breaks ties for
    genuinely ambiguous shapes such as a bare 16-digit Evri ID or a
    12-digit UPS waybill; it never overrides a strong pattern.
    """
    n = cleaned

    # --- Amazon Logistics: real format, real eBay risk ---------------------
    if re.fullmatch(r"TBA\d{12}", n):
        return Detection(
            carrier="Amazon Logistics", family="Amazon Logistics",
            format_name="Amazon Logistics TBA", confidence="high",
            ebay_code="Other", recognised=True, upload_number=n,
            warnings=[
                "Amazon Logistics (TBA) numbers often do not carrier-validate on eBay, "
                "so they may not count toward your valid-tracking rate. Ask the supplier "
                "for a USPS/UPS/FedEx number instead."
            ],
        )

    # --- UPS 1Z -------------------------------------------------------------
    if re.fullmatch(r"1Z[0-9A-Z]{16}", n):
        ok = ups_is_valid(n)
        return Detection(
            carrier="UPS", family="UPS", format_name="UPS 1Z", confidence="high",
            ebay_code="UPS", checksum="pass" if ok else "fail",
            checksum_enforced=True, recognised=True, upload_number=n,
            warnings=[] if ok else [
                "UPS check digit does not match - a character was probably mistyped "
                "(watch O/0 and I/1). Re-copy the number from the supplier."
            ],
        )
    if n.startswith("1Z"):
        return Detection(
            carrier="UPS", family="UPS", format_name="UPS 1Z (wrong length)",
            confidence="medium", ebay_code="UPS", recognised=False, upload_number=n,
            warnings=[f"Starts with 1Z like UPS but is {len(n)} characters; a UPS 1Z "
                      "number is exactly 18. A character was probably dropped or added."],
        )

    # --- UPU S10 international postal ---------------------------------------
    if re.fullmatch(r"[A-Z]{2}\d{9}[A-Z]{2}", n):
        country = n[11:13]
        carrier, family, ebay_code = S10_COUNTRY_CARRIERS.get(
            country, (f"Postal (S10 {country})", "Postal (S10)", "Other"))
        ok = s10_is_valid(n)
        return Detection(
            carrier=carrier, family=family, format_name=f"UPU S10 ({country})",
            confidence="high", ebay_code=ebay_code,
            checksum="pass" if ok else "fail", checksum_enforced=True,
            recognised=True, upload_number=n,
            warnings=[] if ok else [
                "S10 checksum does not match - one of the 9 digits was mistyped. "
                "Re-copy the number from the supplier."
            ],
        )

    # --- Named regional / cross-border formats ------------------------------
    if re.fullmatch(r"YT\d{13,18}", n):
        return Detection(carrier="YunExpress", family="YunExpress",
                         format_name="YunExpress YT", confidence="high",
                         ebay_code="Other", recognised=True, upload_number=n)
    if re.fullmatch(r"LP\d{12,16}", n):
        return Detection(carrier="Cainiao", family="Cainiao",
                         format_name="Cainiao LP", confidence="medium",
                         ebay_code="Other", recognised=True, upload_number=n,
                         warnings=["Cainiao LP numbers are cross-border references; make "
                                   "sure eBay accepts the carrier you select for upload."])
    if re.fullmatch(r"C\d{14}", n):
        return Detection(carrier="OnTrac", family="OnTrac", format_name="OnTrac C",
                         confidence="high", ebay_code="Other", recognised=True,
                         upload_number=n)
    if re.fullmatch(r"LX\d{8,14}", n):
        return Detection(carrier="LaserShip", family="LaserShip",
                         format_name="LaserShip LX", confidence="medium",
                         ebay_code="Other", recognised=True, upload_number=n)
    if re.fullmatch(r"H\d{15}", n):
        return Detection(carrier="Evri", family="Evri", format_name="Evri/Hermes H",
                         confidence="medium", ebay_code="Other", recognised=True,
                         upload_number=n)

    # --- USPS with 420 + ZIP routing prefix ----------------------------------
    # 420 + 5-digit ZIP + 22-digit tracking = 30 digits (or +9-digit ZIP = 34).
    # eBay wants the 22-digit core, not the routing prefix.
    m = re.fullmatch(r"420(\d{5}|\d{9})(\d{22})", n)
    if m:
        core = m.group(2)
        return Detection(
            carrier="USPS", family="USPS", format_name="USPS 420+ZIP routing",
            confidence="high", ebay_code="USPS", recognised=True, upload_number=core,
            warnings=["Number carries a 420+ZIP routing prefix; the eBay upload file "
                      f"uses the 22-digit core {core}."],
        )

    if n.isdigit():
        return _detect_numeric(n, declared_family)

    return Detection(upload_number=n)


def _detect_numeric(n: str, declared_family: str | None) -> Detection:
    """Detection for all-digit numbers, where lengths overlap between carriers."""
    length = len(n)

    # FedEx Ground / SmartPost 22-digit numbers start with 96.  Check this
    # before USPS, whose 22-digit numbers start with 91-94.
    if length == 22 and n.startswith("96"):
        return Detection(carrier="FedEx", family="FedEx",
                         format_name="FedEx Ground/SmartPost 22-digit (96)",
                         confidence="high", ebay_code="FedEx", recognised=True,
                         upload_number=n)

    # USPS 20-22 digits.
    if length in (20, 21, 22):
        if n.startswith(USPS_PREFIXES):
            return Detection(carrier="USPS", family="USPS",
                             format_name=f"USPS {length}-digit (known prefix)",
                             confidence="high", ebay_code="USPS", recognised=True,
                             upload_number=n)
        if length == 20 and n.startswith("96"):
            return Detection(carrier="FedEx", family="FedEx",
                             format_name="FedEx SmartPost 20-digit (96)",
                             confidence="medium", ebay_code="FedEx", recognised=True,
                             upload_number=n)
        return Detection(
            carrier="USPS", family="USPS", format_name=f"USPS {length}-digit (probable)",
            confidence="medium", ebay_code="USPS", recognised=True, upload_number=n,
            warnings=[f"{length}-digit number without a known USPS prefix; treated as "
                      "probable USPS. Confirm the carrier with the supplier."],
        )

    # FedEx Express 12-digit (checksum enforced).  A declared UPS 12-digit
    # waybill is the one tie the supplier sheet is allowed to break.
    if length == 12:
        if declared_family == "UPS":
            return Detection(carrier="UPS", family="UPS",
                             format_name="UPS numeric 12-digit (probable)",
                             confidence="medium", ebay_code="UPS", recognised=True,
                             upload_number=n,
                             warnings=["12 digits could also be FedEx Express; accepted "
                                       "as UPS because the supplier declared UPS."])
        ok = fedex12_is_valid(n)
        return Detection(
            carrier="FedEx", family="FedEx", format_name="FedEx Express 12-digit",
            confidence="high" if ok else "medium", ebay_code="FedEx",
            checksum="pass" if ok else "fail", checksum_enforced=True,
            recognised=True, upload_number=n,
            warnings=[] if ok else [
                "FedEx 12-digit check digit does not match - a digit was probably "
                "mistyped, or this is not a FedEx number. Re-copy it from the supplier."
            ],
        )

    # FedEx Ground 15-digit; mod-10 check is advisory only.
    if length == 15:
        ok = gs1_mod10_is_valid(n)
        return Detection(
            carrier="FedEx", family="FedEx", format_name="FedEx Ground 15-digit",
            confidence="high" if ok else "medium", ebay_code="FedEx",
            checksum="advisory_pass" if ok else "advisory_fail",
            recognised=True, upload_number=n,
            warnings=[] if ok else [
                "15-digit number shaped like FedEx Ground but its advisory mod-10 "
                "check fails; double-check the digits with the supplier."
            ],
        )

    # Evri/Hermes parcel IDs are commonly a bare 16 digits.
    if length == 16:
        return Detection(
            carrier="Evri", family="Evri", format_name="Evri/Hermes 16-digit (probable)",
            confidence="medium" if declared_family == "Evri" else "low",
            ebay_code="Other", recognised=True, upload_number=n,
            warnings=["Bare 16-digit IDs are commonly Evri/Hermes but other carriers "
                      "use this length too; confirm the carrier before uploading."],
        )

    # DHL Express 10-11 digits; 10-digit mod-7 check is advisory.
    if length in (10, 11):
        if length == 10:
            ok = dhl10_is_valid(n)
            return Detection(
                carrier="DHL", family="DHL", format_name="DHL 10-digit",
                confidence="high" if ok else "medium", ebay_code="DHL",
                checksum="advisory_pass" if ok else "advisory_fail",
                recognised=True, upload_number=n,
                warnings=[] if ok else [
                    "10-digit number shaped like DHL but its advisory mod-7 check "
                    "fails; double-check the digits with the supplier."
                ],
            )
        return Detection(carrier="DHL", family="DHL", format_name="DHL 11-digit",
                         confidence="medium", ebay_code="DHL", recognised=True,
                         upload_number=n)

    # UPS numeric forms: 26-digit (probable), 9-digit waybill (ambiguous).
    if length == 26:
        return Detection(carrier="UPS", family="UPS",
                         format_name="UPS numeric 26-digit (probable)",
                         confidence="medium", ebay_code="UPS", recognised=True,
                         upload_number=n,
                         warnings=["26-digit numeric form is probably UPS; confirm with "
                                   "the supplier before uploading."])
    if length == 9:
        return Detection(carrier="UPS", family="UPS",
                         format_name="UPS numeric 9-digit (probable)",
                         confidence="low", ebay_code="UPS", recognised=True,
                         upload_number=n,
                         warnings=["9-digit numbers are ambiguous (UPS waybill and other "
                                   "carriers use this length); confirm the carrier."])

    return Detection(upload_number=n)
