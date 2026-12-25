"""CLI smoke tests and report-format tests."""

import contextlib
import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from ebay_tracking_guard import checks, cli, report

ROOT = Path(__file__).resolve().parent.parent


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class TestCLI(unittest.TestCase):
    def test_validate_valid_exit_0(self):
        code, out, _ = run_cli(["validate", "1Z999AA10123456784"])
        self.assertEqual(code, 0)
        self.assertIn("UPS", out)

    def test_validate_invalid_exit_2(self):
        code, out, _ = run_cli(["validate", "9.40011E+21"])
        self.assertEqual(code, 2)
        self.assertIn("scientific notation", out)

    def test_validate_with_declared_carrier(self):
        code, out, _ = run_cli(["validate", "482910375648", "--carrier", "UPS"])
        self.assertEqual(code, 0)
        self.assertIn("UPS", out)

    def test_carriers_command(self):
        code, out, _ = run_cli(["carriers"])
        self.assertEqual(code, 0)
        for name in ("USPS", "UPS", "FedEx", "DHL", "YunExpress"):
            self.assertIn(name, out)

    def test_demo_reproduces_headline_numbers(self):
        code, out, _ = run_cli(["demo"])
        self.assertEqual(code, 0)
        self.assertIn("Orders checked                     14", out)
        self.assertIn("42.9%", out)
        self.assertIn("4 critical, 4 warning, 1 info", out)
        self.assertIn("eBay upload rows: 7", out)
        self.assertIn("Excluded rows: 8", out)

    def test_missing_file_exit_1(self):
        code, _, err = run_cli(["import-orders", "/nonexistent/orders.csv"])
        self.assertEqual(code, 1)
        self.assertIn("not found", err)

    def test_full_flow_import_check_export_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = str(Path(tmp) / "store.json")
            code, out, _ = run_cli(["import-orders", str(ROOT / "examples/orders.csv"),
                                    "--store", store])
            self.assertEqual(code, 0)
            self.assertIn("14 added", out)
            # Re-import is a no-op thanks to dedup.
            code, out, _ = run_cli(["import-orders", str(ROOT / "examples/orders.csv"),
                                    "--store", store])
            self.assertIn("0 added, 14 duplicate", out)
            code, out, _ = run_cli(
                ["import-tracking", str(ROOT / "examples/supplier-tracking.csv"),
                 "--store", store])
            self.assertIn("13 added", out)

            code, out, _ = run_cli(["check", "--store", store, "--today", "2026-12-25"])
            self.assertEqual(code, 0)
            self.assertIn("42.9%", out)

            upload = Path(tmp) / "upload.csv"
            excluded = Path(tmp) / "excluded.csv"
            code, out, _ = run_cli(["export-upload", "--store", store,
                                    "--today", "2026-12-25",
                                    "--output", str(upload),
                                    "--excluded", str(excluded)])
            self.assertEqual(code, 0)
            self.assertIn("7 row(s)", out)
            self.assertTrue(upload.exists() and excluded.exists())

            html_path = Path(tmp) / "report.html"
            code, _, _ = run_cli(["report", "--store", store, "--today", "2026-12-25",
                                  "--format", "html", "--output", str(html_path)])
            self.assertEqual(code, 0)
            self.assertIn("Tracking Guard", html_path.read_text(encoding="utf-8"))


class TestReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from ebay_tracking_guard import importer
        orders, _ = importer.read_orders_csv(ROOT / "examples/orders.csv")
        tracking, _ = importer.read_tracking_csv(ROOT / "examples/supplier-tracking.csv")
        cls.result = checks.run_checks(orders, tracking, today=date(2026, 12, 25))

    def test_dashboard_text(self):
        text = report.dashboard_text(self.result)
        self.assertIn("Valid-tracking rate", text)
        self.assertIn("[CRITICAL]", text)

    def test_markdown_report(self):
        text = report.markdown_report(self.result)
        self.assertIn("| Orders checked | 14 |", text)
        self.assertIn("## Alerts", text)

    def test_json_report_parses(self):
        data = json.loads(report.json_report(self.result))
        self.assertEqual(data["total_orders"], 14)
        self.assertEqual(data["valid_tracking_rate_percent"], 42.9)

    def test_csv_report_header_and_rows(self):
        lines = report.csv_report(self.result).strip().splitlines()
        self.assertIn("Severity", lines[0])
        self.assertEqual(len(lines), 1 + 9)  # header + 9 alerts

    def test_html_self_contained_no_js_no_external(self):
        text = report.html_report(self.result)
        self.assertIn("<style>", text)
        self.assertNotIn("<script", text.lower())
        self.assertNotIn("http://", text)
        self.assertNotIn("https://", text)
        self.assertIn("42.9%", text)

    def test_html_escapes_order_data(self):
        result = checks.run_checks(
            [{"order_id": "<b>1</b>", "title": "x", "sale_date": "2026-12-21",
              "handling_days": 2, "ship_by_date": ""}], [], today=date(2026, 12, 25))
        text = report.html_report(result)
        self.assertNotIn("<b>1</b>", text)
        self.assertIn("&lt;b&gt;", text)


if __name__ == "__main__":
    unittest.main()
