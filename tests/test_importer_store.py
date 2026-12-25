"""CSV import (header sniffing, aliases, row errors) and store tests."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from ebay_tracking_guard import importer
from ebay_tracking_guard.store import Store


def write_tmp(test_case, name, content):
    tmp = tempfile.TemporaryDirectory()
    test_case.addCleanup(tmp.cleanup)
    path = Path(tmp.name) / name
    path.write_text(content, encoding="utf-8")
    return path


class TestHeaderSniffingAndAliases(unittest.TestCase):
    def test_title_and_blank_rows_before_header(self):
        path = write_tmp(self, "orders.csv",
                         "My eBay export\nGenerated yesterday\n\n"
                         "Order Number,Item Title,Sale Date,Handling Days\n"
                         "1001,Widget,2026-12-21,2\n")
        orders, errors = importer.read_orders_csv(path)
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]["order_id"], "1001")
        self.assertEqual(errors, [])

    def test_alias_spellings(self):
        path = write_tmp(self, "orders.csv",
                         "eBay Order ID,Listing ID,Custom Label,Buyer Username,"
                         "Sold Date,Handling Time,Transaction Number\n"
                         "1001,356001,SKU-1,bob,2026-12-21,3 business days,TXN1\n")
        orders, _ = importer.read_orders_csv(path)
        self.assertEqual(orders[0]["item_number"], "356001")
        self.assertEqual(orders[0]["sku"], "SKU-1")
        self.assertEqual(orders[0]["buyer"], "bob")
        self.assertEqual(orders[0]["handling_days"], 3)
        self.assertEqual(orders[0]["transaction_id"], "TXN1")

    def test_tracking_aliases(self):
        path = write_tmp(self, "tracking.csv",
                         "Order No,Tracking No,Courier,Dispatch Date\n"
                         "1001,9400111899562847391057,USPS,2026-12-22\n")
        tracking, errors = importer.read_tracking_csv(path)
        self.assertEqual(tracking[0]["carrier_declared"], "USPS")
        self.assertEqual(tracking[0]["shipped_date"], "2026-12-22")
        self.assertEqual(errors, [])

    def test_missing_header_raises(self):
        path = write_tmp(self, "bad.csv", "hello,world\n1,2\n")
        with self.assertRaises(ValueError):
            importer.read_orders_csv(path)

    def test_missing_required_column_raises(self):
        path = write_tmp(self, "bad.csv", "Item Title,Sale Date\nWidget,2026-12-21\n")
        with self.assertRaises(ValueError):
            importer.read_orders_csv(path)

    def test_row_missing_order_id_is_error_not_crash(self):
        path = write_tmp(self, "orders.csv",
                         "Order Number,Item Title\n,Widget\n1002,Gadget\n")
        orders, errors = importer.read_orders_csv(path)
        self.assertEqual([o["order_id"] for o in orders], ["1002"])
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["line"], 2)

    def test_unparseable_date_reported_but_row_kept(self):
        path = write_tmp(self, "orders.csv",
                         "Order Number,Sale Date\n1001,not-a-date\n")
        orders, errors = importer.read_orders_csv(path)
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]["sale_date"], "")
        self.assertTrue(any("sale date" in e["error"] for e in errors))

    def test_blank_rows_skipped(self):
        path = write_tmp(self, "orders.csv",
                         "Order Number,Item Title\n1001,Widget\n\n\n1002,Gadget\n")
        orders, errors = importer.read_orders_csv(path)
        self.assertEqual(len(orders), 2)
        self.assertEqual(errors, [])

    def test_bom_tolerated(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "orders.csv"
        path.write_bytes(b"\xef\xbb\xbfOrder Number,Item Title\n1001,Widget\n")
        orders, _ = importer.read_orders_csv(path)
        self.assertEqual(orders[0]["order_id"], "1001")


class TestParsingHelpers(unittest.TestCase):
    def test_parse_date_iso(self):
        self.assertEqual(importer.parse_date("2026-12-21"), date(2026, 12, 21))

    def test_parse_date_us_format(self):
        self.assertEqual(importer.parse_date("12/21/2026"), date(2026, 12, 21))

    def test_parse_date_with_time(self):
        self.assertEqual(importer.parse_date("2026-12-21 14:32:00"), date(2026, 12, 21))

    def test_parse_date_month_name(self):
        self.assertEqual(importer.parse_date("21 Dec 2026"), date(2026, 12, 21))

    def test_parse_date_garbage(self):
        self.assertIsNone(importer.parse_date("whenever"))
        self.assertIsNone(importer.parse_date(""))

    def test_parse_handling_days(self):
        self.assertEqual(importer.parse_handling_days("2"), 2)
        self.assertEqual(importer.parse_handling_days("3 business days"), 3)
        self.assertEqual(importer.parse_handling_days("Same day"), 0)
        self.assertIsNone(importer.parse_handling_days(""))


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "store.json"

    def test_save_and_load_roundtrip(self):
        store = Store(self.path)
        store.load()
        store.add_orders([{"order_id": "1001", "item_number": "1",
                           "transaction_id": "T1"}])
        store.save()
        again = Store(self.path)
        again.load()
        self.assertEqual(len(again.data["orders"]), 1)

    def test_backup_created_on_second_save(self):
        store = Store(self.path)
        store.load()
        store.save()
        self.assertFalse(store.backup_path.exists())
        store.record_history("check", {})
        store.save()
        self.assertTrue(store.backup_path.exists())

    def test_no_tmp_file_left_after_save(self):
        store = Store(self.path)
        store.load()
        store.save()
        self.assertFalse(self.path.with_suffix(".json.tmp").exists())
        json.loads(self.path.read_text(encoding="utf-8"))  # valid JSON

    def test_corrupt_main_recovers_from_backup(self):
        store = Store(self.path)
        store.load()
        store.add_orders([{"order_id": "1001", "item_number": "", "transaction_id": ""}])
        store.save()
        store.save()  # now .bak holds the good copy
        self.path.write_text("{not json", encoding="utf-8")
        recovered = Store(self.path)
        recovered.load()
        self.assertTrue(recovered.recovered_from_backup)
        self.assertEqual(len(recovered.data["orders"]), 1)

    def test_dedup_orders_on_reimport(self):
        store = Store(self.path)
        store.load()
        order = {"order_id": "1001", "item_number": "1", "transaction_id": "T1"}
        self.assertEqual(store.add_orders([order]), {"added": 1, "duplicates": 0})
        self.assertEqual(store.add_orders([order]), {"added": 0, "duplicates": 1})

    def test_dedup_tracking_ignores_spacing(self):
        store = Store(self.path)
        store.load()
        first = {"order_id": "1001", "tracking_number": "9400 1118 9956"}
        second = {"order_id": "1001", "tracking_number": "940011189956"}
        self.assertEqual(store.add_tracking([first])["added"], 1)
        self.assertEqual(store.add_tracking([second])["duplicates"], 1)

    def test_history_recorded(self):
        store = Store(self.path)
        store.load()
        store.record_history("import_orders", {"added": 3})
        self.assertEqual(store.data["history"][0]["action"], "import_orders")
        self.assertIn("at", store.data["history"][0])

    def test_missing_file_loads_empty(self):
        store = Store(self.path)
        data = store.load()
        self.assertEqual(data["orders"], [])


if __name__ == "__main__":
    unittest.main()
