"""曝光點取樣：新樣本當下查 Safe Browsing、ISP DNS、Jam 頁面規則（查詢函式注入）。"""
import unittest

import exposure_sample as es
from gapcheck.pagecheck import PageEvidence

SAMPLES = [
    {"host": "evil.top", "url": "https://evil.top/pay", "created_at": "2026-12-01", "cofacts_scam": "true"},
    {"host": "gone.shop", "url": "http://gone.shop/", "created_at": "2026-12-02", "cofacts_scam": ""},
]
SHOP = PageEvidence(("shop_scam", ["cod", "order"]), True, ["cod"], "", "mobile")


def fakes(calls):
    def sb(urls):
        calls["sb"] = list(urls)
        return {"evil.top/pay": {"SOCIAL_ENGINEERING", "MALWARE"}}

    def dns(hosts):
        calls["dns"] = list(hosts)
        return ["live", "nxdomain"]

    def page(host, url):
        calls.setdefault("page", []).append((host, url))
        return SHOP
    return sb, dns, page


class CheckRowsTest(unittest.TestCase):
    def setUp(self):
        self.calls = {}
        self.rows = es.check_rows(SAMPLES, "2026-12-08", "2026-12-05", *fakes(self.calls))

    def test_safe_browsing_gets_the_full_link(self):
        self.assertEqual(self.calls["sb"], ["https://evil.top/pay", "http://gone.shop/"])
        self.assertEqual(self.rows[0]["sb"], "MALWARE;SOCIAL_ENGINEERING")
        self.assertEqual(self.rows[1]["sb"], "")

    def test_dns_is_checked_per_host(self):
        self.assertEqual(self.calls["dns"], ["evil.top", "gone.shop"])
        self.assertEqual([r["dns"] for r in self.rows], ["live", "nxdomain"])

    def test_page_is_fetched_only_when_the_site_resolves(self):
        self.assertEqual(self.calls["page"], [("evil.top", "https://evil.top/pay")])
        self.assertEqual((self.rows[0]["page_hit"], self.rows[0]["page_signals"], self.rows[0]["page_ua"]),
                         ("shop_scam", "cod", "mobile"))
        self.assertEqual((self.rows[1]["page_hit"], self.rows[1]["page_signals"]), ("", ""))

    def test_rows_keep_sample_and_timing(self):
        r = self.rows[0]
        self.assertEqual((r["host"], r["cofacts_scam"], r["sampled_at"], r["snapshot"], r["lag_days"]),
                         ("evil.top", "true", "2026-12-08", "2026-12-05", "7"))
        self.assertEqual(set(r), set(es.SAMPLE_FIELDS))

    def test_no_samples_checks_nothing(self):
        calls = {}
        self.assertEqual(es.check_rows([], "2026-12-08", "s", *fakes(calls)), [])
        self.assertEqual(calls, {})


class WindowTest(unittest.TestCase):
    CREATED = {"a": "2026-12-01T01:00:00Z", "b": "2026-12-05T03:00:00Z", "c": "2026-12-05T16:00:00Z"}

    def test_last_day_of_the_archive_is_partial_and_left_for_next_week(self):
        self.assertEqual(es.complete_days(self.CREATED), {"a": "2026-12-01T01:00:00Z"})

    def test_first_run_starts_a_week_before_the_last_complete_day(self):
        self.assertEqual(es.since_day([], "2026-12-05"), "2026-11-27")

    def test_later_runs_start_after_the_last_sampled_day(self):
        old = [{"created_at": "2026-11-30"}, {"created_at": "2026-12-02"}]
        self.assertEqual(es.since_day(old, "2026-12-05"), "2026-12-02")


class RecheckTest(unittest.TestCase):
    QUIET = {"host": "quiet.shop", "url": "https://quiet.shop/pay", "sampled_at": "2026-12-08", "sb": "",
             "dns": "live"}
    GONE = {"host": "gone.top", "url": "http://gone.top/", "sampled_at": "2026-12-08", "sb": "", "dns": "live"}
    DOWN = {"host": "gone.top", "source": "down", "at": "2026-12-08", "evidence": "2026-12-10"}

    def test_recheck_queries_only_what_is_missing_and_records_events(self):
        calls = {}

        def sb(urls):
            calls["sb"] = list(urls)
            return {"quiet.shop/pay": {"SOCIAL_ENGINEERING"}}

        def dns(hosts):
            calls["dns"] = list(hosts)
            return ["isp_blocked"]

        def alive(host, url):
            calls.setdefault("alive", []).append(host)
            return host == "quiet.shop"

        rows, checked = es.recheck_events([self.QUIET, self.GONE], [self.DOWN], "2026-12-11", sb, dns, alive)
        calls["alive"].sort()  # 平行查詢，呼叫順序不固定
        self.assertEqual(calls, {"sb": ["https://quiet.shop/pay"], "dns": ["quiet.shop"],
                                 "alive": ["gone.top", "quiet.shop"]})
        self.assertEqual(checked, 2)
        self.assertEqual([(r["host"], r["source"], r["at"], r["evidence"]) for r in rows],
                         [("gone.top", "down", "2026-12-08", "2026-12-11"),
                          ("quiet.shop", "safebrowsing", "2026-12-11", "SOCIAL_ENGINEERING"),
                          ("quiet.shop", "isp", "2026-12-11", "isp_blocked")])

    def test_nothing_due_queries_nothing(self):
        def boom(*_):
            raise AssertionError("should not be called")
        self.assertEqual(es.recheck_events([], [self.DOWN], "2026-12-11", boom, boom, boom), ([self.DOWN], 0))


class LagTest(unittest.TestCase):
    def test_lag_is_whole_days_between_submit_and_check(self):
        self.assertEqual(es.lag_days("2026-12-01", "2026-12-08"), 7)
        self.assertEqual(es.lag_days("2026-12-08", "2026-12-08"), 0)


if __name__ == "__main__":
    unittest.main()
