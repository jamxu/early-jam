import unittest
from datetime import date

from gapcheck.rdap import base_domain, bucket, lag_range, registration_date, summarize_lags


class TestBaseDomain(unittest.TestCase):
    def test_takes_last_two_labels(self):
        self.assertEqual(base_domain("un.bullionve.shop"), "bullionve.shop")

    def test_keeps_three_labels_for_second_level_suffix(self):
        self.assertEqual(base_domain("a.b.com.tw"), "b.com.tw")

    def test_returns_none_for_shared_hosting_suffix(self):
        self.assertIsNone(base_domain("fvips.ctoserver0905.workers.dev"))
        self.assertIsNone(base_domain("etlhsaa.eu.cc"))


class TestRegistrationDate(unittest.TestCase):
    def test_reads_registration_event(self):
        resp = {"events": [{"eventAction": "expiration", "eventDate": "2027-10-26T23:59:59Z"},
                           {"eventAction": "registration", "eventDate": "2025-10-26T03:16:55.0Z"}]}
        self.assertEqual(registration_date(resp), date(2025, 10, 26))

    def test_missing_event_is_none(self):
        self.assertIsNone(registration_date({"events": []}))


class TestLag(unittest.TestCase):
    def test_range_spans_listing_month(self):
        self.assertEqual(lag_range("2026-10", date(2026, 9, 25)), (6, 36))

    def test_bucket_uses_month_midpoint(self):
        self.assertEqual(bucket((6, 36)), "8–30 天")
        self.assertEqual(bucket((-10, 20)), "≤7 天")
        self.assertEqual(bucket((400, 430)), "> 365 天")

    def test_summary_counts_and_median(self):
        s = summarize_lags([(0, 30), (10, 40), (100, 130)])
        self.assertEqual(s["n"], 3)
        self.assertEqual(s["median_mid"], 25)
        self.assertEqual(s["buckets"]["8–30 天"], 2)


if __name__ == "__main__":
    unittest.main()
