"""依詐騙類型各自對照名單：釣魚對 Safe Browsing 與釣魚名單、詐騙與假購物對 165、賭博與色情對 ISP DNS。"""
import unittest

from gapcheck.comparators import compare, render_type_rows

EV_CLEAN = "sb=none; dns=live; stopped=no"


def flag(domain, kind, day="2026-11-28", evidence=EV_CLEAN, public=False):
    return {"domain": domain, "risk_type": kind, "detected_at": day, "evidence": evidence,
            "public_at_detection": str(public).lower()}


LABELS = [
    flag("p1.top", "phishing", evidence="sb=SOCIAL_ENGINEERING; dns=live; stopped=no", public=True),
    flag("p2.top", "phishing"),  # 之後 Safe Browsing 才標記
    flag("p3.top", "phishing"),  # CERT Polska 同一天收錄
    flag("s1.top", "shop_scam"),  # 165 晚 5 天收錄
    flag("s2.top", "fraud", evidence="sb=none; dns=live; stopped=yes", public=True),
    flag("s3.top", "shop_scam"),  # 還沒被收錄
    flag("g1.top", "gambling"),  # ISP 晚 2 天擋
    flag("g1.top", "gambling", day="2026-11-30"),  # 重複標記只看第一次
    flag("a1.top", "adult", evidence="sb=none; dns=isp_blocked; stopped=no", public=True),
    flag("x1.top", "gore"),
]
EVENTS = [{"domain": "p2.top", "source": "safebrowsing", "public_at": "2026-11-29"},
          {"domain": "g1.top", "source": "isp", "public_at": "2026-11-30"},
          {"domain": "s1.top", "source": "safebrowsing", "public_at": "2026-11-29"}]  # 不是 165，不算
LISTED = [{"domain": "p3.top", "source": "cert-pl", "listed": "2026-11-28"},
          {"domain": "s1.top", "source": "tw165", "listed": "2026-12-03"},
          {"domain": "g1.top", "source": "tw165", "listed": "2026-11-29"}]  # 賭博不對照 165


def by_type(groups):
    return {g["type"]: g for g in groups}


class TestCompare(unittest.TestCase):
    def setUp(self):
        self.g = by_type(compare(LABELS, EVENTS, LISTED))

    def test_three_groups_in_fixed_order(self):
        self.assertEqual([g["type"] for g in compare(LABELS, EVENTS, LISTED)],
                         ["Phishing", "Fraud and scam shops", "Gambling and adult"])

    def test_phishing_against_safe_browsing_and_phishing_lists(self):
        p = self.g["Phishing"]
        self.assertEqual((p["flags"], p["before"], p["later"], p["unlisted"]), (3, 2, [1], 0))

    def test_scams_against_165_only(self):
        s = self.g["Fraud and scam shops"]
        self.assertEqual((s["flags"], s["before"], s["later"], s["unlisted"]), (3, 1, [5], 1))
        self.assertEqual(s["comparator"], "Taiwan 165")

    def test_gambling_against_isp_dns_only(self):
        g = self.g["Gambling and adult"]
        self.assertEqual((g["flags"], g["before"], g["later"], g["unlisted"]), (2, 1, [2], 0))

    def test_other_types_are_not_compared(self):
        self.assertEqual(sum(g["flags"] for g in self.g.values()), 8)

    def test_empty_input(self):
        self.assertTrue(all(g["flags"] == 0 for g in compare([], [], [])))


class TestWaiting(unittest.TestCase):
    def test_comparator_list_older_than_the_flags_is_waiting(self):
        g = by_type(compare(LABELS, EVENTS, LISTED, latest={"tw165": "2026-10-01", "tw165-invest": "2025-12-31"}))
        s = g["Fraud and scam shops"]
        self.assertEqual(s["latest"], "2026-10-01")
        self.assertTrue(s["waiting"])  # s3 未收錄，而 165 最新一批還早於 Jam 的標記

    def test_fresh_list_is_not_waiting(self):
        g = by_type(compare(LABELS, EVENTS, LISTED, latest={"tw165": "2026-12-01"}))
        self.assertFalse(g["Fraud and scam shops"]["waiting"])

    def test_live_checks_never_wait(self):
        g = by_type(compare(LABELS, EVENTS, LISTED, latest={}))
        self.assertFalse(g["Gambling and adult"]["waiting"])

    def test_waiting_row_names_the_month_the_list_reaches(self):
        html = render_type_rows(compare([flag("s3.top", "shop_scam")], [], [], latest={"tw165": "2026-10-01"}))
        self.assertIn("waiting for the next list (latest covers October 2026)", html)


class TestWaitingDoesNotHideResults(unittest.TestCase):
    def test_a_real_result_wins_over_waiting(self):
        labels = [flag("s2.top", "fraud", evidence="sb=none; dns=live; stopped=yes", public=True),
                  flag("s3.top", "shop_scam", day="2026-11-29")]
        html = render_type_rows(compare(labels, [], [], latest={"tw165": "2026-10-01"}))
        self.assertIn("JamBrowser was not earlier", html)
        self.assertNotIn("waiting", html)


class TestRender(unittest.TestCase):
    def test_rows_show_counts_and_median_lead(self):
        html = render_type_rows(compare(LABELS, EVENTS, LISTED))
        self.assertEqual(html.count("<tr>"), 3)
        self.assertIn("<td>Fraud and scam shops</td><td>Taiwan 165</td>", html)
        self.assertIn('<td class="num">1 of 2</td>', html)  # Jam 較早 1 筆，共 2 筆有名單收錄
        self.assertIn("5 days", html)

    def test_no_listing_yet_has_no_median(self):
        html = render_type_rows(compare([flag("s3.top", "shop_scam")], [], []))
        self.assertIn('<td class="num">0 of 0</td>', html)
        self.assertIn("no listing yet", html)


if __name__ == "__main__":
    unittest.main()
