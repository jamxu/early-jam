"""補跑指定日：CI 手動觸發時設 WATCH_DATE，daily_watch 用它取代「昨天」。"""
import unittest
from datetime import date

import daily_watch


class TestDefaultDay(unittest.TestCase):
    def test_yesterday_without_watch_date(self):
        self.assertEqual(daily_watch.default_day({}, date(2026, 12, 16)), "2026-12-15")

    def test_empty_watch_date_means_yesterday(self):
        self.assertEqual(daily_watch.default_day({"WATCH_DATE": " "}, date(2026, 12, 16)), "2026-12-15")

    def test_watch_date_replaces_yesterday(self):
        self.assertEqual(daily_watch.default_day({"WATCH_DATE": "2026-12-13"}, date(2026, 12, 16)), "2026-12-13")

    def test_rejects_a_malformed_date(self):
        with self.assertRaises(SystemExit):
            daily_watch.default_day({"WATCH_DATE": "12/13"}, date(2026, 12, 16))

    def test_rejects_today_or_later(self):
        with self.assertRaises(SystemExit):
            daily_watch.default_day({"WATCH_DATE": "2026-12-16"}, date(2026, 12, 16))


if __name__ == "__main__":
    unittest.main()
