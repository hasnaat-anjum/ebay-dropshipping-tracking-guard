"""Carrier detection, checksum and damage-detection tests."""

import unittest

from ebay_tracking_guard import carriers
from ebay_tracking_guard.validate import clean_tracking_number, validate_tracking_number


def make_s10(prefix, serial8, country):
    return f"{prefix}{serial8}{carriers.s10_check_digit(serial8)}{country}"


def make_ups(body15):
    return f"1Z{body15}{carriers.ups_check_digit(body15)}"


def make_fedex12(body11):
    return f"{body11}{carriers.fedex12_check_digit(body11)}"


class TestCleaningAndDamage(unittest.TestCase):
    def test_clean_strips_spaces_hyphens_and_uppercases(self):
        self.assertEqual(clean_tracking_number(" 1z8a2f-4190 3123 "), "1Z8A2F41903123")

    def test_scientific_notation_is_invalid_and_unrecoverable(self):
        r = validate_tracking_number("9.40011E+21")
        self.assertFalse(r.valid)
        self.assertIn("scientific notation", r.issues[0])
        self.assertIn("cannot be recovered", r.issues[0])

    def test_scientific_notation_lowercase_e(self):
        self.assertFalse(validate_tracking_number("9.20123e+21").valid)

    def test_trailing_float_damage(self):
        r = validate_tracking_number("9400111899562847391057.0")
        self.assertFalse(r.valid)
        self.assertIn("trailing '.0'", r.issues[0])

    def test_empty_is_invalid(self):
        self.assertFalse(validate_tracking_number("").valid)
        self.assertFalse(validate_tracking_number("   ").valid)

    def test_bad_characters_invalid(self):
        self.assertFalse(validate_tracking_number("9400#123456789").valid)

    def test_placeholder_word(self):
        self.assertFalse(validate_tracking_number("test").valid)
        self.assertFalse(validate_tracking_number("TBD").valid)

    def test_placeholder_all_same_digit(self):
        r = validate_tracking_number("0000000000")
        self.assertFalse(r.valid)
        self.assertIn("placeholder", r.issues[0])

    def test_placeholder_sequential(self):
        self.assertFalse(validate_tracking_number("123456789012").valid)
        self.assertFalse(validate_tracking_number("987654321098").valid)

    def test_placeholder_repeated_pattern(self):
        self.assertFalse(validate_tracking_number("121212121212").valid)

    def test_too_short(self):
        r = validate_tracking_number("12345")
        self.assertFalse(r.valid)
        self.assertIn("too short", r.issues[0])


class TestS10(unittest.TestCase):
    def test_known_valid_s10(self):
        r = validate_tracking_number("RR123456785GB")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "Royal Mail")
        self.assertEqual(r.checksum, "pass")

    def test_s10_china_post(self):
        r = validate_tracking_number(make_s10("LX", "12345678", "CN"))
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "China Post")
        self.assertEqual(r.ebay_code, "Other")

    def test_s10_us_is_usps(self):
        r = validate_tracking_number(make_s10("RA", "11223344", "US"))
        self.assertTrue(r.valid)
        self.assertEqual(r.ebay_code, "USPS")

    def test_s10_bad_checksum_invalid(self):
        good = make_s10("LX", "12345678", "CN")
        bad = good[:10] + str((int(good[10]) + 1) % 10) + good[11:]
        r = validate_tracking_number(bad)
        self.assertFalse(r.valid)
        self.assertEqual(r.checksum, "fail")

    def test_s10_check_digit_10_becomes_0(self):
        # Find a serial whose raw check value is 10; S10 maps it to 0.
        for i in range(100000):
            serial = f"{i:08d}"
            total = sum(int(d) * w for d, w in zip(serial, carriers.S10_WEIGHTS))
            if 11 - (total % 11) == 10:
                self.assertEqual(carriers.s10_check_digit(serial), 0)
                self.assertTrue(validate_tracking_number(
                    make_s10("RR", serial, "GB")).valid)
                return
        self.fail("no serial found with raw check 10")

    def test_s10_check_digit_11_becomes_5(self):
        for i in range(100000):
            serial = f"{i:08d}"
            total = sum(int(d) * w for d, w in zip(serial, carriers.S10_WEIGHTS))
            if 11 - (total % 11) == 11:
                self.assertEqual(carriers.s10_check_digit(serial), 5)
                self.assertTrue(validate_tracking_number(
                    make_s10("RR", serial, "GB")).valid)
                return
        self.fail("no serial found with raw check 11")


class TestUPS(unittest.TestCase):
    def test_known_valid_ups(self):
        # UPS's own documentation example.
        r = validate_tracking_number("1Z999AA10123456784")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "UPS")
        self.assertEqual(r.checksum, "pass")
        self.assertEqual(r.ebay_code, "UPS")

    def test_generated_ups_valid(self):
        self.assertTrue(validate_tracking_number(make_ups("8A2F41903123456")).valid)

    def test_ups_bad_check_digit_invalid(self):
        good = make_ups("8A2F41903123456")
        bad = good[:17] + str((int(good[17]) + 1) % 10)
        r = validate_tracking_number(bad)
        self.assertFalse(r.valid)
        self.assertIn("check digit", r.issues[0])

    def test_ups_wrong_length_invalid(self):
        r = validate_tracking_number("1Z8A2F41903123456")  # 17 chars
        self.assertFalse(r.valid)
        self.assertEqual(r.carrier, "UPS")

    def test_ups_lowercase_and_spaces_cleaned(self):
        r = validate_tracking_number("1z 999aa1 0123 4567 84")
        self.assertTrue(r.valid)

    def test_ups_numeric_26_probable(self):
        r = validate_tracking_number("48291037564829103756482910")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "UPS")
        self.assertEqual(r.confidence, "medium")

    def test_ups_numeric_9_low_confidence(self):
        r = validate_tracking_number("482910375")
        self.assertTrue(r.valid)
        self.assertEqual(r.confidence, "low")

    def test_ups_numeric_12_when_declared_ups(self):
        r = validate_tracking_number("482910375648", declared_carrier="UPS")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "UPS")


class TestUSPSFedExDHL(unittest.TestCase):
    def test_usps_22_known_prefix_high_confidence(self):
        r = validate_tracking_number("9400111899562847391057")
        self.assertTrue(r.valid)
        self.assertEqual((r.carrier, r.confidence, r.ebay_code), ("USPS", "high", "USPS"))

    def test_usps_20_digit(self):
        r = validate_tracking_number("94001118995628473910")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "USPS")

    def test_usps_unknown_prefix_medium_with_warning(self):
        r = validate_tracking_number("4829103756482910375648")
        self.assertTrue(r.valid)
        self.assertEqual(r.confidence, "medium")
        self.assertTrue(r.warnings)

    def test_usps_420_zip_routing_strips_to_core(self):
        core = "9400111899562847391057"
        r = validate_tracking_number("42090210" + core)
        self.assertTrue(r.valid)
        self.assertEqual(r.upload_number, core)
        self.assertTrue(any("420" in w for w in r.warnings))

    def test_fedex12_valid_checksum(self):
        r = validate_tracking_number(make_fedex12("78451296304"))
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "FedEx")
        self.assertEqual(r.checksum, "pass")

    def test_fedex12_bad_checksum_invalid(self):
        good = make_fedex12("78451296304")
        bad = good[:11] + str((int(good[11]) + 1) % 10)
        self.assertFalse(validate_tracking_number(bad).valid)

    def test_fedex15_ground(self):
        body = "48291037564829"
        total = sum(int(d) * (3 if i % 2 == 0 else 1)
                    for i, d in enumerate(reversed(body)))
        number = body + str((10 - total % 10) % 10)
        r = validate_tracking_number(number)
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "FedEx")
        self.assertEqual(r.checksum, "advisory_pass")

    def test_fedex22_starting_96(self):
        r = validate_tracking_number("9648291037564829103756")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "FedEx")

    def test_fedex20_starting_96(self):
        r = validate_tracking_number("96482910375648291037")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "FedEx")

    def test_dhl10_advisory_pass(self):
        r = validate_tracking_number("1234567891")  # 123456789 mod 7 = 1
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "DHL")
        self.assertEqual(r.checksum, "advisory_pass")

    def test_dhl10_advisory_fail_warns_but_valid(self):
        body = "482910375"
        bad = body + str((int(body) % 7 + 1) % 10)
        r = validate_tracking_number(bad)
        self.assertTrue(r.valid)
        self.assertEqual(r.checksum, "advisory_fail")
        self.assertTrue(r.warnings)

    def test_dhl11(self):
        r = validate_tracking_number("48291037564")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "DHL")


class TestRegionalAndRisk(unittest.TestCase):
    def test_amazon_tba_valid_but_not_ebay_ready(self):
        r = validate_tracking_number("TBA123456789012")
        self.assertTrue(r.valid)
        self.assertFalse(r.ebay_ready)
        self.assertTrue(any("do not carrier-validate" in w for w in r.warnings))

    def test_yunexpress(self):
        r = validate_tracking_number("YT4829103756482910")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "YunExpress")

    def test_cainiao_lp(self):
        r = validate_tracking_number("LP48291037564829")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "Cainiao")

    def test_ontrac(self):
        r = validate_tracking_number("C48291037564829")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "OnTrac")

    def test_lasership(self):
        r = validate_tracking_number("LX4829103756")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "LaserShip")

    def test_evri_16_digit_probable(self):
        r = validate_tracking_number("4021987654321098", declared_carrier="Evri")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "Evri")

    def test_evri_h_format(self):
        r = validate_tracking_number("H482910375648291")
        self.assertTrue(r.valid)
        self.assertEqual(r.carrier, "Evri")

    def test_unknown_format_invalid_low_confidence(self):
        r = validate_tracking_number("ABCDEFGHJK")
        self.assertFalse(r.valid)
        self.assertEqual(r.confidence, "low")
        self.assertEqual(r.carrier, "Unknown")

    def test_declared_mismatch_warns(self):
        r = validate_tracking_number(make_ups("8A2F41903123456"),
                                     declared_carrier="USPS")
        self.assertTrue(r.valid)
        self.assertTrue(any("declared USPS" in w for w in r.warnings))

    def test_declared_match_no_mismatch_warning(self):
        r = validate_tracking_number(make_ups("8A2F41903123456"),
                                     declared_carrier="UPS Ground")
        self.assertFalse(any("declared" in w for w in r.warnings))

    def test_carrier_alias_normalisation(self):
        self.assertEqual(carriers.normalise_carrier_name("FedEx SmartPost"), "FedEx")
        self.assertEqual(carriers.normalise_carrier_name("hermes"), "Evri")
        self.assertIsNone(carriers.normalise_carrier_name("Acme Couriers"))
        self.assertIsNone(carriers.normalise_carrier_name(""))


if __name__ == "__main__":
    unittest.main()
