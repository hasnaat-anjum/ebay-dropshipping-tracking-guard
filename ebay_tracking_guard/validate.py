"""Single tracking-number validation: cleaning, damage and placeholder
detection, then carrier detection from :mod:`.carriers`.

The two failure modes this module exists to catch before upload:

* **Excel damage** - a long USPS number pasted into a spreadsheet cell
  formatted as a number becomes ``9.40011E+21`` (scientific notation) or
  gains a trailing ``.0``.  The original digits are gone; no tool can
  recover them.  We say so plainly instead of guessing.
* **Placeholder numbers** - ``123456789012``, ``0000000000``, ``test`` and
  friends that a supplier (or a rushed seller) typed to fill the box.
  Uploading one is worse than uploading nothing.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from . import carriers

PLACEHOLDER_WORDS = {"TEST", "TESTING", "NA", "N/A", "NONE", "TBD", "PENDING",
                     "XXX", "XXXX", "TRACKING", "NOTRACKING", "DUMMY", "SAMPLE"}

_SCIENTIFIC_RE = re.compile(r"^\d+(\.\d+)?[eE][+-]?\d+$")
_TRAILING_FLOAT_RE = re.compile(r"^(\d{8,})\.0+$")


def clean_tracking_number(raw: str) -> str:
    """Strip spaces/hyphens and uppercase, the way carriers print numbers."""
    return re.sub(r"[\s\-]+", "", (raw or "").strip()).upper()


def _is_placeholder(cleaned: str) -> str | None:
    """Return a reason string when the number is an obvious placeholder."""
    if cleaned in PLACEHOLDER_WORDS:
        return f"'{cleaned}' is placeholder text, not a tracking number."
    if len(cleaned) < 8:
        return (f"Only {len(cleaned)} characters - too short for any carrier "
                "tracking number.")
    if len(set(cleaned)) == 1:
        return f"All characters are the same ('{cleaned[0]}') - a placeholder, not a real number."
    if cleaned.isdigit():
        ascending = "123456789012345678901234567890"
        descending = "987654321098765432109876543210"
        if cleaned in ascending or cleaned in descending:
            return "Sequential digits (123456789...) - a placeholder, not a real number."
        # Repeated short pattern, e.g. 121212121212 or 123123123123.
        for period in (2, 3):
            if len(cleaned) >= 10 and cleaned == (cleaned[:period] * 12)[:len(cleaned)]:
                return "Repeated digit pattern - a placeholder, not a real number."
    return None


@dataclass
class ValidationResult:
    """Full verdict for one tracking number."""

    raw: str
    cleaned: str
    carrier: str = "Unknown"
    family: str = "Unknown"
    format_name: str = "unrecognised"
    confidence: str = "low"           # high | medium | low
    valid: bool = False               # format recognised and enforced checks pass
    ebay_ready: bool = False          # valid AND safe to put in the eBay upload file
    ebay_code: str = "Other"          # suggested "Shipping Carrier Used" value
    upload_number: str = ""           # number to write into the upload file
    checksum: str = "not_applicable"
    declared_carrier: str | None = None
    issues: list[str] = field(default_factory=list)    # blocking problems
    warnings: list[str] = field(default_factory=list)  # non-blocking risks

    def to_dict(self) -> dict:
        return asdict(self)


def validate_tracking_number(raw: str, declared_carrier: str | None = None) -> ValidationResult:
    """Validate one tracking number, optionally against a declared carrier.

    ``valid`` means the format is recognised and every enforced check digit
    passes.  ``ebay_ready`` is stricter: Amazon TBA numbers are format-valid
    but not eBay-ready, because eBay may not carrier-validate them.
    """
    raw_text = "" if raw is None else str(raw)
    stripped = raw_text.strip()
    declared_family = carriers.normalise_carrier_name(declared_carrier)
    result = ValidationResult(raw=raw_text, cleaned=clean_tracking_number(raw_text),
                              declared_carrier=declared_carrier)

    # --- empty -------------------------------------------------------------
    if not stripped:
        result.issues.append("Tracking number is empty.")
        return result

    # --- Excel damage: scientific notation ----------------------------------
    if _SCIENTIFIC_RE.match(stripped.replace(",", "")):
        result.cleaned = stripped.upper()
        result.format_name = "Excel scientific notation (damaged)"
        result.issues.append(
            f"'{stripped}' is Excel scientific notation: the spreadsheet converted the "
            "tracking number to a number and the original digits are lost. This cannot "
            "be recovered - re-export the supplier file with the tracking column "
            "formatted as Text, or ask the supplier for the number again."
        )
        return result

    # --- Excel damage: trailing .0 float ------------------------------------
    float_match = _TRAILING_FLOAT_RE.match(stripped)
    if float_match:
        result.cleaned = float_match.group(1)
        result.format_name = "Excel float damage (trailing .0)"
        result.issues.append(
            f"'{stripped}' has a trailing '.0' from Excel float conversion. The digits "
            "may also have been rounded, so do not just delete the '.0' - re-export "
            "with the tracking column formatted as Text."
        )
        return result

    cleaned = result.cleaned

    # --- characters no carrier uses ------------------------------------------
    if not re.fullmatch(r"[0-9A-Z]+", cleaned):
        result.issues.append(
            f"'{stripped}' contains characters no carrier uses in a tracking number. "
            "Copy it again from the supplier, without punctuation."
        )
        return result

    # --- placeholders ---------------------------------------------------------
    placeholder = _is_placeholder(cleaned)
    if placeholder:
        result.format_name = "placeholder"
        result.issues.append(placeholder + " Ask the supplier for the real tracking number.")
        return result

    # --- carrier detection -----------------------------------------------------
    detection = carriers.detect(cleaned, declared_family)
    result.carrier = detection.carrier
    result.family = detection.family
    result.format_name = detection.format_name
    result.confidence = detection.confidence
    result.ebay_code = detection.ebay_code
    result.checksum = detection.checksum
    result.upload_number = detection.upload_number or cleaned
    result.warnings.extend(detection.warnings)

    if not detection.recognised:
        if detection.carrier != "Unknown":
            # e.g. 1Z with the wrong length: carrier guessed, format broken.
            result.issues.append(
                f"Looks like {detection.carrier} but the format is wrong "
                f"({detection.format_name}). Re-copy the number from the supplier."
            )
        else:
            result.issues.append(
                f"'{cleaned}' does not match any known carrier format "
                "(USPS/UPS/FedEx/DHL/S10/regional). It may be an internal supplier "
                "reference rather than a carrier tracking number."
            )
        return result

    if detection.checksum_enforced and detection.checksum == "fail":
        result.issues.append(
            f"{detection.carrier} check digit fails, so at least one character is "
            "wrong. Do not upload it - get the number re-sent by the supplier."
        )
        return result

    result.valid = True

    # Amazon TBA: format-valid, but a valid-tracking risk on eBay.
    if detection.family == "Amazon Logistics":
        result.ebay_ready = False
        return result

    result.ebay_ready = True

    # Declared-vs-detected mismatch is a warning here; the checks engine
    # raises it as an alert with order context.
    if declared_family and detection.family not in ("Unknown",) \
            and not _families_compatible(declared_family, detection.family):
        result.warnings.append(
            f"Supplier declared {declared_carrier} but the number is shaped like "
            f"{detection.carrier}. Upload it under {detection.ebay_code}, or confirm "
            "with the supplier."
        )
    return result


def _families_compatible(declared: str, detected: str) -> bool:
    """True when a declared family plausibly covers the detected family."""
    if declared == detected:
        return True
    postal = {"Postal (S10)", "China Post", "Royal Mail", "USPS"}
    if declared in postal and detected in postal:
        # S10 country decides the exact postal operator; a seller writing
        # "China Post" for an S10 CN number is right, not a mismatch.
        return declared == "Postal (S10)" or detected == "Postal (S10)" \
            or (declared, detected) in {("China Post", "Cainiao"), ("Cainiao", "China Post")}
    if {declared, detected} == {"Cainiao", "China Post"}:
        return True
    return False
