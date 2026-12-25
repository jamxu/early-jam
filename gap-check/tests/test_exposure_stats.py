"""曝光點取樣第 3 步：/progress 依 Cofacts 標記公開統計（純函式）。"""
import unittest

from gapcheck import exposure_stats as xs


def sample(host, scam="", sb="", dns="live", page_hit="", jam_label="unlisted", sampled_at="2026-12-08", lag="3"):
    return {"host": host, "cofacts_scam": scam, "sb": sb, "dns": dns, "page_hit": page_hit, "jam_label": jam_label,
            "sampled_at": sampled_at, "lag_days": lag}


def ev(host, source, at="2026-12-10", evidence=""):
    return {"host": host, "source": source, "at": at, "evidence": evidence}


SAMPLES = [
    sample("a.top", scam="true", sb="MALWARE", lag="1"),
    sample("b.top", scam="true", page_hit="shop_scam", lag="5", sampled_at="2026-12-15"),
    sample("c.top", dns="isp_blocked", jam_label="CRITICAL", lag="7"),
    sample("d.top", lag="2"),
]
EVENTS = [
    ev("b.top", "safebrowsing", evidence="SOCIAL_ENGINEERING"),
    ev("d.top", "jam"),
    ev("d.top", "down", "2026-12-09", "2026-12-11"),  # 已下線，Safe Browsing、ISP 都沒擋過
    ev("a.top", "down", "2026-12-10", "2026-12-10"),  # 只連不上一天，不算下線
]


class GroupTest(unittest.TestCase):
    def setUp(self):
        self.st = xs.exposure_stats(SAMPLES, EVENTS)

    def test_warnings_when_sampled(self):
        a = self.st["all"]
        self.assertEqual((a["n"], a["sb"], a["isp"], a["jam"]), (4, 1, 1, 2))

    def test_warnings_after_sampling(self):
        a = self.st["all"]
        self.assertEqual((a["sb_later"], a["isp_later"], a["jam_later"]), (1, 0, 1))

    def test_offline_counts_only_three_days_down_and_those_never_warned(self):
        a = self.st["all"]
        self.assertEqual((a["offline"], a["offline_unwarned"]), (1, 1))

    def test_jam_listing_later_is_not_counted_again_when_page_rules_warned_at_sampling(self):
        st = xs.exposure_stats([sample("b.top", page_hit="shop_scam")], [ev("b.top", "jam")])
        self.assertEqual((st["all"]["jam"], st["all"]["jam_later"]), (1, 0))

    def test_a_bad_sample_date_is_rejected(self):
        with self.assertRaises(ValueError):
            xs.exposure_stats([sample("a.top", sampled_at="<b>x</b>")], [])

    def test_split_by_cofacts_scam_tag(self):
        self.assertEqual((self.st["scam"]["n"], self.st["scam"]["sb"], self.st["scam"]["jam"]), (2, 1, 1))
        self.assertEqual((self.st["other"]["n"], self.st["other"]["isp"]), (2, 1))

    def test_range_and_median_lag(self):
        self.assertEqual((self.st["first"], self.st["last"], self.st["lag"]), ("2026-12-08", "2026-12-15", 3.5))


class RenderTest(unittest.TestCase):
    def test_small_samples_are_collecting_and_show_counts_only(self):
        row = xs.render_exposure_row(xs.exposure_stats(SAMPLES, EVENTS))
        self.assertIn('<span class="pill run">Collecting</span>', row)
        self.assertIn("<td>Tracked, not part of the Phase 0 decision</td>", row)
        self.assertIn("4 links sampled 2026-12-08 to 2026-12-15", row)
        self.assertIn("Safe Browsing 1, Taiwan ISP DNS 1, JamBrowser 2", row)
        self.assertIn("Not yet checked by a person", row)
        self.assertIn('"later" counts cover only the days rechecked so far', row)
        self.assertNotIn("%", row)
        for host in ("a.top", "b.top", "c.top", "d.top"):
            self.assertNotIn(host, row)

    def test_thirty_samples_are_measured(self):
        many = [sample(f"h{i}.top") for i in range(xs.MIN_SAMPLE)]
        self.assertIn("Measured</span>", xs.render_exposure_row(xs.exposure_stats(many, [])))

    def test_no_samples_gives_no_row(self):
        self.assertIsNone(xs.exposure_stats([], []))


if __name__ == "__main__":
    unittest.main()
