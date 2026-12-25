"""Matching, alerts, deadlines, valid-rate maths and export tests."""

import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

from ebay_tracking_guard import checks, export

TODAY = date(2026, 12, 25)  # a Friday
USPS_A = "9400111899562847391057"
USPS_B = "9205590164917312754098"
USPS_C = "9405511899562847391024"
UPS_A = "1Z999AA10123456784"


def order(order_id, sale="2026-12-21", handling=2, **extra):
    base = {"order_id": order_id, "item_number": f"356{order_id}", "sku": f"SKU-{order_id}",
            "title": f"Item {order_id}", "buyer": "buyer", "sale_date": sale,
            "handling_days": handling, "ship_by_date": "", "transaction_id": f"TXN{order_id}"}
    base.update(extra)
    return base


def tracking(order_id, number, carrier="USPS", shipped="2026-12-22"):
    return {"order_id": order_id, "tracking_number": number,
            "carrier_declared": carrier, "shipped_date": shipped, "uploaded_date": ""}


def codes(result):
    return [a["code"] for a in result["alerts"]]


class TestBusinessDays(unittest.TestCase):
    def test_friday_plus_one_is_monday(self):
        self.assertEqual(checks.add_business_days(date(2026, 12, 25), 1),
                         date(2026, 12, 28))

    def test_monday_plus_two_is_wednesday(self):
        self.assertEqual(checks.add_business_days(date(2026, 12, 21), 2),
                         date(2026, 12, 23))

    def test_zero_handling_same_day_even_weekend(self):
        self.assertEqual(checks.add_business_days(date(2026, 12, 26), 0),
                         date(2026, 12, 26))

    def test_saturday_plus_one_is_monday(self):
        self.assertEqual(checks.add_business_days(date(2026, 12, 26), 1),
                         date(2026, 12, 28))

    def test_ship_by_date_wins_over_handling(self):
        o = order("1", ship_by_date="2026-12-30")
        self.assertEqual(checks.handling_deadline(o), date(2026, 12, 30))

    def test_no_dates_no_deadline(self):
        o = order("1", sale="", handling=None)
        self.assertIsNone(checks.handling_deadline(o))


class TestMatchingAndAlerts(unittest.TestCase):
    def test_valid_on_time_counts(self):
        result = checks.run_checks([order("1001")], [tracking("1001", USPS_A)],
                                   today=TODAY)
        self.assertEqual(result["valid_on_time_orders"], 1)
        self.assertEqual(result["valid_tracking_rate_percent"], 100.0)
        self.assertEqual(result["alerts"], [])

    def test_duplicate_across_orders_critical_and_not_counted(self):
        orders = [order("1001"), order("1002")]
        rows = [tracking("1001", USPS_A), tracking("1002", USPS_A)]
        result = checks.run_checks(orders, rows, today=TODAY)
        self.assertIn("duplicate_tracking", codes(result))
        self.assertEqual(result["valid_on_time_orders"], 0)
        self.assertEqual(result["duplicate_tracking_numbers"], [USPS_A])

    def test_carrier_mismatch_warning(self):
        result = checks.run_checks([order("1001")],
                                   [tracking("1001", UPS_A, carrier="USPS")],
                                   today=TODAY)
        self.assertIn("carrier_mismatch", codes(result))
        # Still counts: the number itself is valid and on time.
        self.assertEqual(result["valid_on_time_orders"], 1)

    def test_unmatched_tracking_warning(self):
        result = checks.run_checks([order("1001")], [tracking("9999", USPS_A)],
                                   today=TODAY)
        self.assertIn("unmatched_tracking", codes(result))
        self.assertEqual(result["unmatched_tracking_rows"], 1)

    def test_missing_overdue_critical(self):
        result = checks.run_checks([order("1001")], [], today=TODAY)
        self.assertIn("missing_tracking_overdue", codes(result))
        self.assertEqual(result["failed_orders"], 1)

    def test_missing_due_tomorrow_at_risk(self):
        # Sale Thu 24th + 1 business day = deadline Fri 25th (today).
        result = checks.run_checks([order("1001", sale="2026-12-24", handling=1)],
                                   [], today=TODAY)
        self.assertIn("missing_tracking_at_risk", codes(result))
        self.assertEqual(result["pending_orders"], 1)

    def test_missing_future_is_info(self):
        result = checks.run_checks([order("1001", sale="2026-12-24", handling=2)],
                                   [], today=TODAY)
        self.assertIn("missing_tracking", codes(result))
        self.assertEqual(result["alert_counts"]["info"], 1)

    def test_late_upload_warning_and_not_counted(self):
        result = checks.run_checks(
            [order("1001", sale="2026-12-18", handling=2)],
            [tracking("1001", USPS_A, shipped="2026-12-24")], today=TODAY)
        self.assertIn("late_upload", codes(result))
        self.assertEqual(result["valid_on_time_orders"], 0)
        self.assertEqual(result["failed_orders"], 1)

    def test_invalid_tracking_critical(self):
        result = checks.run_checks([order("1001")],
                                   [tracking("1001", "9.40011E+21")], today=TODAY)
        self.assertIn("invalid_tracking", codes(result))
        self.assertEqual(result["alert_counts"]["critical"], 1)

    def test_tba_warning_and_not_counted(self):
        result = checks.run_checks(
            [order("1001")],
            [tracking("1001", "TBA123456789012", carrier="Amazon Logistics")],
            today=TODAY)
        self.assertIn("amazon_tba_risk", codes(result))
        self.assertEqual(result["valid_on_time_orders"], 0)

    def test_more_than_six_tracking_critical(self):
        numbers = [f"94001118995628473910{i:02d}" for i in range(7)]
        rows = [tracking("1001", n) for n in numbers]
        result = checks.run_checks([order("1001")], rows, today=TODAY)
        self.assertIn("too_many_tracking", codes(result))

    def test_alerts_sorted_by_severity(self):
        orders = [order("1001"), order("1002", sale="2026-12-24", handling=2)]
        rows = [tracking("1001", "9.40011E+21")]
        result = checks.run_checks(orders, rows, today=TODAY)
        severities = [a["severity"] for a in result["alerts"]]
        self.assertEqual(severities, sorted(severities,
                                            key=checks.SEVERITY_ORDER.get))

    def test_every_alert_has_fix_text(self):
        result = checks.run_checks([order("1001"), order("1002")],
                                   [tracking("1001", USPS_A), tracking("1002", USPS_A),
                                    tracking("9999", USPS_B)], today=TODAY)
        self.assertTrue(result["alerts"])
        for alert in result["alerts"]:
            self.assertTrue(alert["fix"])


class TestValidRateMaths(unittest.TestCase):
    def test_nineteen_of_twenty_is_95_percent(self):
        orders = [order(str(1000 + i)) for i in range(20)]
        rows = [tracking(str(1000 + i), f"94001118995628473910{i:02d}")
                for i in range(19)]
        result = checks.run_checks(orders, rows, today=TODAY)
        self.assertEqual(result["valid_tracking_rate_percent"], 95.0)
        self.assertEqual(result["orders_needed_for_threshold"], 0)

    def test_needed_and_projection(self):
        # 14 orders, 6 counting, 2 pending, 6 failed (the demo shape):
        # rate 42.9%, needed ceil(0.95*14)-6 = 8, best 8/14 = 57.1%.
        orders = [order(str(1001 + i)) for i in range(14)]
        for o in orders[12:]:
            o["sale_date"], o["handling_days"] = "2026-12-24", 2  # pending
        rows = [tracking(str(1001 + i), f"94001118995628473910{i:02d}")
                for i in range(6)]
        result = checks.run_checks(orders, rows, today=TODAY)
        self.assertEqual(result["valid_on_time_orders"], 6)
        self.assertEqual(result["pending_orders"], 2)
        self.assertEqual(result["failed_orders"], 6)
        self.assertEqual(result["valid_tracking_rate_percent"], 42.9)
        self.assertEqual(result["orders_needed_for_threshold"], 8)
        self.assertFalse(result["threshold_reachable"])
        self.assertEqual(result["projected_best_percent"], 57.1)
        self.assertEqual(result["projected_worst_percent"], 42.9)

    def test_empty_orders_zero_rate(self):
        result = checks.run_checks([], [], today=TODAY)
        self.assertEqual(result["valid_tracking_rate_percent"], 0.0)
        self.assertEqual(result["orders_needed_for_threshold"], 0)


class TestExport(unittest.TestCase):
    def setUp(self):
        self.orders = [order("1001"), order("1002"), order("1003"), order("1004")]
        self.rows = [
            tracking("1001", USPS_A),
            tracking("1002", "TBA123456789012", carrier="Amazon Logistics"),
            tracking("1003", "9.40011E+21"),
            tracking("9999", USPS_B),
            # 1004 has no tracking at all
        ]
        self.result = checks.run_checks(self.orders, self.rows, today=TODAY)
        self.upload, self.excluded = export.build_upload_rows(self.orders, self.result)

    def test_only_valid_matched_rows_uploaded(self):
        self.assertEqual(len(self.upload), 1)
        self.assertEqual(self.upload[0]["Order Number"], "1001")
        self.assertEqual(self.upload[0]["Tracking Number"], USPS_A)
        self.assertEqual(self.upload[0]["Shipping Carrier Used"], "USPS")
        self.assertEqual(self.upload[0]["Shipping Status"], "Shipped")

    def test_excluded_rows_have_reasons(self):
        self.assertEqual(len(self.excluded), 4)  # TBA, damaged, unmatched, missing
        reasons = " | ".join(r["Reason"] for r in self.excluded)
        self.assertIn("Amazon Logistics", reasons)
        self.assertIn("scientific notation", reasons)
        self.assertIn("not found", reasons)
        self.assertIn("No tracking number", reasons)

    def test_upload_columns_exact_and_quoted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "upload.csv"
            export.write_upload_csv(self.upload, path)
            text = path.read_text(encoding="utf-8")
            with open(path, newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
        self.assertEqual(list(rows[0].keys()), export.UPLOAD_COLUMNS)
        # Tracking number is quoted text, never a bare number Excel can mangle.
        self.assertIn(f'"{USPS_A}"', text)
        self.assertEqual(rows[0]["Tracking Number"], USPS_A)

    def test_mismatch_exports_detected_carrier(self):
        orders = [order("1001")]
        rows = [tracking("1001", UPS_A, carrier="USPS")]
        result = checks.run_checks(orders, rows, today=TODAY)
        upload, _ = export.build_upload_rows(orders, result)
        self.assertEqual(upload[0]["Shipping Carrier Used"], "UPS")

    def test_six_per_order_cap_in_export(self):
        orders = [order("1001")]
        rows = [tracking("1001", f"94001118995628473910{i:02d}") for i in range(7)]
        result = checks.run_checks(orders, rows, today=TODAY)
        upload, excluded = export.build_upload_rows(orders, result)
        self.assertEqual(len(upload), 6)
        self.assertEqual(len(excluded), 1)
        self.assertIn("cap", excluded[0]["Reason"])

    def test_duplicate_excluded_from_upload(self):
        orders = [order("1001"), order("1002")]
        rows = [tracking("1001", USPS_A), tracking("1002", USPS_A)]
        result = checks.run_checks(orders, rows, today=TODAY)
        upload, excluded = export.build_upload_rows(orders, result)
        self.assertEqual(upload, [])
        self.assertEqual(len(excluded), 2)


if __name__ == "__main__":
    unittest.main()
