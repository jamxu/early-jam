"""進度頁第 02 節圖表：兩張對數折線圖（每日數量、每日各風險類型標記數），產生內嵌 SVG。"""
import re
import unittest
from collections import Counter

from gapcheck.pilotchart import LEFT, RIGHT, W, kind_counts, log_y, render_charts, spread


def day(d, flagged, public=0, cands=0, promoted=0, kinds=None, catch_up=False):
    return {"day": d, "scored": 70000, "flagged": flagged, "public": public, "candidates": cands,
            "promoted": promoted, "kinds": Counter(kinds or {}), "catch_up": catch_up}


STATS = [
    day("2026-11-22", 51, kinds={"suspicious_new": 38, "fraud": 9, "gambling": 3, "adult": 1}, catch_up=True),
    day("2026-11-24", 463, 43, kinds={"suspicious_new": 400, "phishing": 43, "fraud": 19, "gambling": 1}),
    day("2026-11-26", 10, 4, 35, 1, kinds={"gambling": 5, "phishing": 4, "gore": 1}),
    day("2026-11-30", 1, 0, 94, 0, kinds={"shop_scam": 1}),
    day("2026-12-01", 0, 0, 12, 0),
]


class TestLogScale(unittest.TestCase):
    def test_zero_sits_on_the_baseline_and_the_top_tick_at_the_top(self):
        self.assertEqual(log_y(0, 1000, top=10, bottom=310), 310)
        self.assertEqual(log_y(1000, 1000, top=10, bottom=310), 10)

    def test_larger_values_are_higher_and_decades_are_evenly_spaced(self):
        ys = [log_y(v, 1000, 10, 310) for v in (0, 9, 99, 999)]
        self.assertEqual(ys, sorted(ys, reverse=True))
        self.assertAlmostEqual(ys[0] - ys[1], ys[1] - ys[2], delta=0.5)


class TestSpread(unittest.TestCase):
    def test_keeps_order_and_pushes_overlapping_labels_apart(self):
        self.assertEqual(spread([100, 104, 100, 200], 14), [100, 128, 114, 200])

    def test_labels_pushed_past_the_limit_move_back_up_together(self):
        self.assertEqual(spread([290, 290, 290, 100], 16, limit=290), [258, 274, 290, 100])

    def test_labels_already_apart_do_not_move(self):
        self.assertEqual(spread([10, 50, 90], 14), [10, 50, 90])


class TestKindCounts(unittest.TestCase):
    def test_rare_kinds_fold_into_other(self):
        counts = kind_counts(Counter({"gambling": 5, "phishing": 4, "gore": 1, "malware": 1}))
        self.assertEqual(counts, [("phishing", 4), ("gambling", 5), ("other", 2)])

    def test_day_without_flags_has_no_kinds(self):
        self.assertEqual(kind_counts(Counter()), [])


class TestRenderCharts(unittest.TestCase):
    def setUp(self):
        self.html = render_charts(STATS, method_changed="2026-11-27")
        self.daily, self.kinds = self.html.split("</figure>")[:2]

    def test_one_line_per_series_and_one_hover_title_per_day_listing_every_series(self):
        self.assertEqual(self.daily.count('class="series-line"'), 4)
        self.assertIn("<title>2026-11-24 · Flagged 463 · Already public 43</title>", self.daily)
        self.assertIn("<title>2026-11-30 · Flagged 1 · Already public 0 · Candidates 94 · Later flagged 0</title>",
                      self.daily)
        self.assertEqual(self.daily.count('class="day"'), len(STATS))

    def test_dots_carry_no_title_of_their_own_so_overlapping_dots_hide_nothing(self):
        self.assertNotRegex(self.html, r'class="dot"[^>]*/><title>')
        self.assertEqual(len(re.findall(r"<title>\d{4}-", self.html)), 2 * len(STATS))

    def test_days_before_candidates_existed_are_a_gap_not_zero(self):
        self.assertNotIn("2026-11-24 · Candidates", self.html)
        self.assertNotIn("2026-11-22 · Later flagged", self.html)

    def test_catch_up_days_and_method_change_are_marked(self):
        self.assertIn("Catch-up run", self.html)
        self.assertEqual(self.html.count('class="method"'), 2)  # 兩張圖都畫分界線

    def test_first_and_last_day_sit_inside_the_plot_not_on_the_axis(self):
        xs = [float(x) for x in re.findall(r'class="dot" cx="([\d.]+)"', self.html)]
        self.assertGreater(min(xs), LEFT + 15)
        self.assertLess(max(xs), W - RIGHT - 15)

    def test_axis_says_it_is_logarithmic_and_both_charts_are_labelled_images(self):
        self.assertIn("log scale", self.html)
        self.assertEqual(len(re.findall(r'<svg [^>]*role="img"', self.html)), 2)
        self.assertEqual(len(re.findall(r"<svg [^>]*aria-labelledby=", self.html)), 2)

    def test_one_line_per_risk_type_with_daily_counts_and_zero_days(self):
        # 7 種：suspicious new、fraud、gambling、adult、phishing、other（gore）、scam shop
        self.assertEqual(self.kinds.count('class="series-line"'), 7)
        self.assertIn("<title>2026-11-24 · suspicious new 400 · phishing 43 · fraud 19 · gambling 1</title>", self.kinds)
        self.assertIn("<title>2026-11-26 · gambling 5 · phishing 4 · other 1</title>", self.kinds)  # 多到少
        self.assertIn("<title>2026-12-01 · no flags</title>", self.kinds)
        self.assertEqual(self.kinds.count('class="dot"'), 7 * len(STATS))  # 0 筆的日子畫在底線，不斷線
        self.assertIn("log scale", self.kinds)
        self.assertNotIn('class="bar', self.html)

    def test_lines_end_with_their_name_and_period_total_not_the_last_day(self):
        self.assertIn(">scam shop 1</text>", self.kinds)
        self.assertIn(">suspicious new 438</text>", self.kinds)
        self.assertIn(">Flagged 525</text>", self.daily)
        self.assertIn(">Candidates 141</text>", self.daily)
        self.assertEqual(self.html.count(">Total</text>"), 2)

    def test_legends_list_series_and_only_the_kinds_seen(self):
        for name in ("Flagged", "Already public", "Candidates", "Later flagged", "scam shop", "other"):
            self.assertIn(f"</i>{name}</li>", self.html)
        self.assertNotIn("</i>false ad</li>", self.html)

    def test_x_follows_the_calendar_so_missing_days_leave_a_gap(self):
        xs = [float(x) for x in re.findall(r'class="dot" cx="([\d.]+)"[^>]*fill="#257de0"', self.daily)]
        gaps = [b - a for a, b in zip(xs, xs[1:])]  # 22→24→26→30→12/01：2、2、4、1 天
        self.assertAlmostEqual(gaps[2], 2 * gaps[0], places=0)
        self.assertAlmostEqual(gaps[0], 2 * gaps[3], places=0)

    def test_newest_day_always_gets_an_x_label(self):
        many = [day(f"2026-11-{d:02d}", 1, kinds={"fraud": 1}) for d in range(1, 15)]
        self.assertIn(">11-14</text>", render_charts(many, method_changed="2026-11-27"))

    def test_large_end_values_fit_inside_the_svg(self):
        html_ = render_charts([day("2026-11-30", 12345, 12345, 12345, 12345, {"fraud": 12345})], "2026-11-27")
        x = float(re.search(r'class="end-label" x="([\d.]+)"', html_).group(1))
        self.assertLessEqual(x + len("Already public 12,345") * 7.9, W)

    def test_no_script_so_the_page_csp_is_unchanged(self):
        self.assertNotIn("<script", self.html)



class TestOnlyAfterMethodChange(unittest.TestCase):
    def test_no_method_caption_when_every_day_is_after_the_change(self):
        from gapcheck.pilotchart import render_charts
        html = render_charts([day("2026-11-26", 3), day("2026-11-27", 2)], "2026-11-27")
        self.assertNotIn("drops to zero", html)
        self.assertNotIn('class="method"', html)

    def test_method_caption_kept_when_earlier_days_exist(self):
        from gapcheck.pilotchart import render_charts
        html = render_charts([day("2026-11-24", 3), day("2026-11-26", 2)], "2026-11-27")
        self.assertIn("drops to zero", html)


if __name__ == "__main__":
    unittest.main()
