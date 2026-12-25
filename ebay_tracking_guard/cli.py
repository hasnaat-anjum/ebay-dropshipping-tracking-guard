"""Command-line interface.

Subcommands: validate, import-orders, import-tracking, check,
export-upload, dashboard, report, demo, carriers.

Exit codes: 0 = success (for ``validate``: number is valid),
1 = usage/IO error, 2 = ``validate`` found the number invalid.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from . import carriers, checks, export, importer, report
from .store import Store
from .validate import validate_tracking_number

DEFAULT_STORE = "tracking-guard-store.json"
# The bundled demo data is a fixed snapshot, so the demo always checks it
# "as of" this date and always prints the same, verifiable numbers.
DEMO_TODAY = date(2026, 12, 25)


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _load_store(path: str) -> Store:
    store = Store(path)
    store.load()
    if store.recovered_from_backup:
        print(f"Warning: store {path} was corrupt; recovered from {store.backup_path}.",
              file=sys.stderr)
    return store


def _parse_today(value: str | None) -> date:
    if not value:
        return date.today()
    parsed = importer.parse_date(value)
    if parsed is None:
        raise ValueError(f"Could not parse --today date: {value!r} (use YYYY-MM-DD).")
    return parsed


def _run_check(store: Store, today: date, threshold: float) -> dict:
    result = checks.run_checks(store.data["orders"], store.data["tracking"],
                               today=today, threshold=threshold)
    store.record_history("check", {
        "today": result["today"],
        "total_orders": result["total_orders"],
        "valid_tracking_rate_percent": result["valid_tracking_rate_percent"],
        "alert_counts": result["alert_counts"],
    })
    return result


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------

def cmd_validate(args: argparse.Namespace) -> int:
    result = validate_tracking_number(args.tracking_number, args.carrier)
    print(f"Input:            {result.raw}")
    print(f"Cleaned:          {result.cleaned}")
    print(f"Carrier:          {result.carrier} ({result.format_name})")
    print(f"Confidence:       {result.confidence}")
    print(f"Check digit:      {result.checksum}")
    print(f"Valid format:     {'yes' if result.valid else 'NO'}")
    print(f"eBay-ready:       {'yes' if result.ebay_ready else 'NO'}")
    print(f"eBay carrier:     {result.ebay_code}")
    if result.upload_number and result.upload_number != result.cleaned:
        print(f"Upload as:        {result.upload_number}")
    for issue in result.issues:
        print(f"ISSUE:   {issue}")
    for warning in result.warnings:
        print(f"Warning: {warning}")
    return 0 if result.valid else 2


def cmd_import_orders(args: argparse.Namespace) -> int:
    store = _load_store(args.store)
    orders, errors = importer.read_orders_csv(args.file)
    outcome = store.add_orders(orders)
    store.record_history("import_orders", {"file": str(args.file), **outcome,
                                           "row_errors": len(errors)})
    store.save()
    print(f"Orders: {outcome['added']} added, {outcome['duplicates']} duplicate(s) "
          f"skipped, {len(errors)} row error(s). Store now holds "
          f"{len(store.data['orders'])} order(s).")
    for error in errors:
        print(f"  line {error['line']}: {error['error']}")
    return 0


def cmd_import_tracking(args: argparse.Namespace) -> int:
    store = _load_store(args.store)
    tracking, errors = importer.read_tracking_csv(args.file)
    outcome = store.add_tracking(tracking)
    store.record_history("import_tracking", {"file": str(args.file), **outcome,
                                             "row_errors": len(errors)})
    store.save()
    print(f"Tracking: {outcome['added']} added, {outcome['duplicates']} duplicate(s) "
          f"skipped, {len(errors)} row error(s). Store now holds "
          f"{len(store.data['tracking'])} tracking row(s).")
    for error in errors:
        print(f"  line {error['line']}: {error['error']}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    store = _load_store(args.store)
    result = _run_check(store, _parse_today(args.today), args.threshold)
    store.save()
    print(report.dashboard_text(result), end="")
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    return cmd_check(args)


def cmd_export_upload(args: argparse.Namespace) -> int:
    store = _load_store(args.store)
    result = _run_check(store, _parse_today(args.today), args.threshold)
    upload_rows, excluded_rows = export.build_upload_rows(store.data["orders"], result)
    export.write_upload_csv(upload_rows, args.output)
    export.write_excluded_csv(excluded_rows, args.excluded)
    store.record_history("export_upload", {"upload_rows": len(upload_rows),
                                           "excluded_rows": len(excluded_rows),
                                           "output": str(args.output)})
    store.save()
    print(f"eBay upload file: {args.output} ({len(upload_rows)} row(s))")
    print(f"Excluded report:  {args.excluded} ({len(excluded_rows)} row(s) with reasons)")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    store = _load_store(args.store)
    result = _run_check(store, _parse_today(args.today), args.threshold)
    store.save()
    renderers = {"text": report.dashboard_text, "markdown": report.markdown_report,
                 "json": report.json_report, "csv": report.csv_report,
                 "html": report.html_report}
    content = renderers[args.format](result)
    if args.output:
        Path(args.output).write_text(content, encoding="utf-8")
        print(f"Report written to {args.output} ({args.format}).")
    else:
        print(content, end="" if content.endswith("\n") else "\n")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    examples = _repo_root() / "examples"
    orders, order_errors = importer.read_orders_csv(examples / "orders.csv")
    tracking, tracking_errors = importer.read_tracking_csv(examples / "supplier-tracking.csv")
    today = _parse_today(args.today) if args.today else DEMO_TODAY
    result = checks.run_checks(orders, tracking, today=today, threshold=args.threshold)
    upload_rows, excluded_rows = export.build_upload_rows(orders, result)
    print("Demo data: examples/orders.csv + examples/supplier-tracking.csv "
          f"({len(order_errors) + len(tracking_errors)} row errors)")
    print(report.dashboard_text(result), end="")
    print(f"eBay upload rows: {len(upload_rows)}   Excluded rows: {len(excluded_rows)}")
    if args.output_dir:
        out = Path(args.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "sample-dashboard.txt").write_text(report.dashboard_text(result),
                                                  encoding="utf-8")
        (out / "report.md").write_text(report.markdown_report(result), encoding="utf-8")
        (out / "report.html").write_text(report.html_report(result), encoding="utf-8")
        export.write_upload_csv(upload_rows, out / "ebay-tracking-upload.csv")
        export.write_excluded_csv(excluded_rows, out / "excluded-rows.csv")
        print(f"Sample outputs written to {out}/")
    return 0


def cmd_carriers(args: argparse.Namespace) -> int:
    print("Supported carriers and formats")
    print("=" * 72)
    for entry in carriers.CARRIER_FORMATS:
        print(f"{entry['carrier']}")
        print(f"  Format:      {entry['format']}")
        print(f"  Check digit: {entry['check_digit']}")
        print(f"  eBay code:   {entry['ebay_code']}")
    return 0


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tracking_guard",
        description="Validate eBay dropshipping tracking numbers before upload "
                    "and protect your valid-tracking / Top Rated rate.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("validate", help="Validate a single tracking number")
    p.add_argument("tracking_number")
    p.add_argument("--carrier", help="Carrier the supplier declared, e.g. USPS")
    p.set_defaults(handler=cmd_validate)

    for name, handler, help_text in (
            ("import-orders", cmd_import_orders, "Import an orders CSV into the store"),
            ("import-tracking", cmd_import_tracking,
             "Import a supplier tracking CSV into the store")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("file")
        p.add_argument("--store", default=DEFAULT_STORE)
        p.set_defaults(handler=handler)

    def add_check_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--store", default=DEFAULT_STORE)
        p.add_argument("--today", help="Check as of this date (YYYY-MM-DD); "
                                       "default: today")
        p.add_argument("--threshold", type=float, default=checks.TOP_RATED_THRESHOLD,
                       help="Valid-tracking threshold %% (default 95)")

    for name, handler, help_text in (
            ("check", cmd_check, "Run all checks and print the dashboard"),
            ("dashboard", cmd_dashboard, "Same as check: print the dashboard")):
        p = sub.add_parser(name, help=help_text)
        add_check_args(p)
        p.set_defaults(handler=handler)

    p = sub.add_parser("export-upload",
                       help="Write the eBay bulk tracking-upload CSV + excluded report")
    add_check_args(p)
    p.add_argument("--output", default="ebay-tracking-upload.csv")
    p.add_argument("--excluded", default="excluded-rows.csv")
    p.set_defaults(handler=cmd_export_upload)

    p = sub.add_parser("report", help="Write a report in text/markdown/json/csv/html")
    add_check_args(p)
    p.add_argument("--format", choices=("text", "markdown", "json", "csv", "html"),
                   default="markdown")
    p.add_argument("--output", help="Write to this file instead of stdout")
    p.set_defaults(handler=cmd_report)

    p = sub.add_parser("demo", help="Load the bundled demo data and run the full check")
    p.add_argument("--today", help="Override the demo snapshot date (YYYY-MM-DD)")
    p.add_argument("--threshold", type=float, default=checks.TOP_RATED_THRESHOLD)
    p.add_argument("--output-dir",
                   help="Also write sample dashboard/report/upload files here")
    p.set_defaults(handler=cmd_demo)

    p = sub.add_parser("carriers", help="List supported carriers and formats")
    p.set_defaults(handler=cmd_carriers)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except FileNotFoundError as exc:
        print(f"Error: file not found: {exc.filename}", file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
