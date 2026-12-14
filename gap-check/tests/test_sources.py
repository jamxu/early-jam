import unittest

from datetime import date

from gapcheck.sources import (STOPPED_CSV_URL, Record, latest_months, normalize_host, parse_stopped, roc_month_to_iso,
                              stopped_status, stopped_url)


class TestNormalizeHost(unittest.TestCase):
    def test_strips_scheme_path_port_and_case(self):
        self.assertEqual(normalize_host("HTTPS://Car51.net.cn:8080/tiao.php?1"), "car51.net.cn")

    def test_strips_whitespace_and_trailing_dot(self):
        self.assertEqual(normalize_host(" maxstrategye.com. "), "maxstrategye.com")

    def test_keeps_subdomains(self):
        self.assertEqual(normalize_host("UN.bullionve.shop"), "un.bullionve.shop")

    def test_converts_idn_to_punycode(self):
        self.assertEqual(normalize_host("蝦皮購物.shop"), "xn--g2xz4g3ysqif.shop")

    def test_rejects_unparsable(self):
        self.assertIsNone(normalize_host("[abc"))
        self.assertIsNone(normalize_host("bad host.com"))

    def test_rejects_blank_and_ip(self):
        self.assertIsNone(normalize_host("  "))
        self.assertIsNone(normalize_host("154.209.3.50"))


class TestRocMonth(unittest.TestCase):
    def test_converts_roc_year_month(self):
        self.assertEqual(roc_month_to_iso("11510"), "2026-10")
        self.assertEqual(roc_month_to_iso("11412"), "2025-12")

    def test_rejects_malformed(self):
        with self.assertRaises(ValueError):
            roc_month_to_iso("2026-10")


class TestParseStopped(unittest.TestCase):
    TEXT_LINES = [
        "﻿民國年月,網域,網站性質,法律依據,聲請單位",
        "11509,a.shop,金融保險,詐欺犯罪危害防制條例,刑事警察局",
        "11510,A.shop ,電子商務,詐欺犯罪危害防制條例,刑事警察局",
        "11510,b.cc,金融保險,詐欺犯罪危害防制條例,刑事警察局",
        "11510,,金融保險,詐欺犯罪危害防制條例,刑事警察局",
        "民國年月,網域,網站性質,法律依據,聲請單位",
        "11510,[abc,金融保險,詐欺犯罪危害防制條例,刑事警察局",
    ]
    TEXT = "\r\n".join(TEXT_LINES)

    def test_dedupes_keeping_earliest_month_and_skips_bad_rows(self):
        records = parse_stopped(self.TEXT)
        self.assertEqual(records, [Record("a.shop", "2026-09", "金融保險"), Record("b.cc", "2026-10", "金融保險")])

    def test_latest_months_filters_by_month(self):
        records = parse_stopped(self.TEXT)
        self.assertEqual([r.host for r in latest_months(records, 1)], ["b.cc"])
        with self.assertRaises(ValueError):
            latest_months(records, 0)


class TestStoppedUrl(unittest.TestCase):
    LISTED = "https://opdadm.moi.gov.tw/api/v1/no-auth/resource/api/dataset/X/resource/NEW/download"

    @staticmethod
    def dataset(*urls):
        return lambda: {"success": True, "result": {"distribution": [{"resourceDownloadUrl": u} for u in urls]}}

    def test_uses_the_url_data_gov_tw_lists_now(self):
        # 警政署會換資源 ID，舊 ID 可能停在舊資料（57899B46… 停在 2026-10）
        self.assertEqual(stopped_url(self.dataset(self.LISTED)), self.LISTED)

    def test_falls_back_when_nothing_usable_is_listed_or_the_fetch_fails(self):
        self.assertEqual(stopped_url(self.dataset("https://evil.example/x.csv")), STOPPED_CSV_URL)
        self.assertEqual(stopped_url(lambda: {"success": False}), STOPPED_CSV_URL)

        def fail():
            raise OSError("timeout")
        self.assertEqual(stopped_url(fail), STOPPED_CSV_URL)

    def test_fallback_is_not_the_frozen_resource(self):
        self.assertNotIn("57899B46", STOPPED_CSV_URL)


class TestStoppedStatus(unittest.TestCase):
    CSV = "民國年月,網域,網站性質\n11509,a.com,金融保險\n11510,b.com,金融保險\n"

    def test_fresh_until_45_days_after_the_latest_month_ends(self):
        # 10 月底（11/01）＋45 天＝12/16
        self.assertEqual(stopped_status(self.CSV, date(2026, 12, 16)), (True, "stopped.csv: latest 2026-10, due by 2026-12-16"))
        ok, msg = stopped_status(self.CSV, date(2026, 12, 17))
        self.assertFalse(ok)
        self.assertIn("stale", msg)

    def test_no_rows_is_not_fresh(self):
        self.assertFalse(stopped_status("民國年月,網域,網站性質\n", date(2026, 12, 1))[0])


if __name__ == "__main__":
    unittest.main()
