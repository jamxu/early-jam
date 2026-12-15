import unittest

from gapcheck.exposure_review import (MIN_REVIEWED, MIN_UNWARNED, UNWARNED_PER_DAY, extension_stats,
                                      render_extension_row, review_picks)


def sample(host, day="2026-12-10", sb="", dns="live", page_hit="", jam_label="unlisted", cofacts_scam=""):
    return {"host": host, "url": f"https://{host}/", "created_at": day, "sampled_at": day, "sb": sb, "dns": dns,
            "page_hit": page_hit, "jam_label": jam_label, "cofacts_scam": cofacts_scam}


def review(host, risk, verdict=""):
    return {"host": host, "review_verdict": verdict, "review_risk_type": risk}


class TestReviewPicks(unittest.TestCase):
    def test_every_warned_or_cofacts_scam_sample_is_listed(self):
        rows = [sample("a.top", sb="SOCIAL_ENGINEERING"), sample("b.top", dns="isp_blocked"),
                sample("c.top", page_hit="shop_scam"), sample("d.top", jam_label="scam"),
                sample("e.top", cofacts_scam="true")]
        picked = review_picks(rows, set())
        self.assertEqual({r["host"] for r in picked}, {"a.top", "b.top", "c.top", "d.top", "e.top"})
        self.assertTrue(all(r["review_reason"] in ("warned", "cofacts") for r in picked))

    def test_unwarned_samples_are_drawn_per_day_up_to_the_quota(self):
        rows = [sample(f"u{i}.top") for i in range(10)] + [sample(f"v{i}.top", day="2026-12-11") for i in range(2)]
        picked = review_picks(rows, set())
        by_day = {}
        for r in picked:
            by_day.setdefault(r["sampled_at"], []).append(r["review_reason"])
        self.assertEqual(by_day["2026-12-10"], ["unwarned_sample"] * UNWARNED_PER_DAY)
        self.assertEqual(len(by_day["2026-12-11"]), 2)

    def test_draw_is_stable_and_skips_hosts_already_reviewed(self):
        rows = [sample(f"u{i}.top") for i in range(10)]
        first = [r["host"] for r in review_picks(rows, set())]
        self.assertEqual(first, [r["host"] for r in review_picks(list(reversed(rows)), set())])
        later = [r["host"] for r in review_picks(rows, {first[0]})]
        self.assertEqual(later, first[1:])  # 已審的不重抽，也不補抽別的（每天固定那幾筆）

    def test_review_columns_are_blank_for_the_reviewer(self):
        row = review_picks([sample("a.top", sb="MALWARE")], set())[0]
        self.assertEqual((row["review_verdict"], row["review_risk_type"], row["review_note"]), ("", "", ""))


class TestExtensionStats(unittest.TestCase):
    def setUp(self):
        self.samples = [sample("listed.top", jam_label="scam"), sample("page.top", page_hit="shop_scam"),
                        sample("sb.top", sb="SOCIAL_ENGINEERING"), sample("fp.top", page_hit="false_ad"),
                        sample("quiet1.top"), sample("quiet2.top"), sample("quiet3.top"), sample("quiet4.top")]
        self.reviews = [review("listed.top", "fraud"), review("page.top", "shop_scam"), review("sb.top", "phishing"),
                        review("fp.top", "", verdict="benign"), review("quiet1.top", "shop_scam"),
                        review("quiet2.top", "benign")]

    def test_counts_warnings_and_confirmed_scams_per_source(self):
        st = extension_stats(self.samples, self.reviews)
        self.assertEqual(st["reviewed"], 6)
        self.assertEqual(st["listed"], {"warned": 1, "scam": 1})
        self.assertEqual(st["page"], {"warned": 2, "scam": 1})
        self.assertEqual(st["with_page"], {"warned": 3, "scam": 2})
        self.assertEqual(st["sb"], {"warned": 1, "scam": 1})
        self.assertEqual(st["isp"], {"warned": 0, "scam": 0})

    def test_scams_nobody_warned_are_scaled_up_from_the_draw(self):
        # 4 筆沒人警告、審了 2 筆、其中 1 筆是詐騙 → 估計 2 筆；加上有人警告的 3 筆詐騙 = 5
        self.assertEqual(extension_stats(self.samples, self.reviews)["scams_est"], 5.0)

    def test_gambling_and_unsure_do_not_count_as_scams(self):
        reviews = [review("listed.top", "gambling"), review("page.top", "", verdict="unsure")]
        st = extension_stats(self.samples, reviews)
        self.assertEqual((st["reviewed"], st["listed"]), (1, {"warned": 1, "scam": 0}))

    def test_scaling_is_done_per_sampling_day(self):
        # 12/10：4 筆沒人警告、審 1 筆是詐騙 → 4；12/11：1 筆沒人警告、審 1 筆不是 → 0；有人警告的詐騙 0
        samples = [sample(f"a{i}.top") for i in range(4)] + [sample("b.top", day="2026-12-11")]
        st = extension_stats(samples, [review("a0.top", "fraud"), review("b.top", "benign")])
        self.assertEqual(st["scams_est"], 4.0)
        self.assertEqual(st["unwarned_reviewed"], 2)

    def test_a_host_sampled_on_two_days_counts_once(self):
        samples = [sample("a.top", jam_label="scam"), sample("a.top", day="2026-12-11", jam_label="scam")]
        st = extension_stats(samples, [review("a.top", "fraud")])
        self.assertEqual((st["reviewed"], st["listed"]), (1, {"warned": 1, "scam": 1}))
        self.assertEqual(len(review_picks(samples, set())), 1)

    def test_reviews_of_hosts_not_sampled_are_ignored(self):
        self.assertEqual(extension_stats(self.samples, [review("other.top", "fraud")])["reviewed"], 0)


class TestRenderExtensionRow(unittest.TestCase):
    def test_collecting_until_enough_reviews_and_no_rates_yet(self):
        st = extension_stats([sample("a.top", jam_label="scam")], [review("a.top", "fraud")])
        html = render_extension_row(st)
        self.assertIn("Collecting", html)
        self.assertIn(f"1 of {MIN_REVIEWED}", html)
        self.assertNotIn("%", html)

    def test_rates_wait_for_enough_reviewed_samples_nobody_warned_about(self):
        samples = [sample(f"s{i}.top", jam_label="scam") for i in range(MIN_REVIEWED)]
        html = render_extension_row(extension_stats(samples, [review(s["host"], "fraud") for s in samples]))
        self.assertIn("Collecting", html)
        self.assertIn(f"0 of {MIN_UNWARNED}", html)
        self.assertNotIn("%", html)

    def test_measured_row_shows_precision_and_detection_without_any_host(self):
        warned = [sample(f"s{i}.top", jam_label="scam") for i in range(MIN_REVIEWED)]
        quiet = [sample(f"q{i}.top", day=f"2026-11-{i + 1:02d}") for i in range(MIN_UNWARNED)]
        reviews = [review(s["host"], "fraud") for s in warned] + [review(s["host"], "benign") for s in quiet]
        html = render_extension_row(extension_stats(warned + quiet, reviews))
        self.assertIn("Measured", html)
        self.assertIn("100%", html)
        self.assertNotIn(".top", html)


if __name__ == "__main__":
    unittest.main()
