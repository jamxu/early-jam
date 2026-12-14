import unittest

from gapcheck.coverage_gap import coverage_gap, render_gap_row


def label(domain, kind="fraud", detected="2026-11-28", public="false"):
    return {"domain": domain, "risk_type": kind, "detected_at": detected, "public_at_detection": public}


def risky(domain, detected="2026-11-28", verdict="risky", kind=""):
    return {"domain": domain, "detected_at": detected, "verdict": verdict, "risk_type": kind}


def event(domain, source, at):
    return {"domain": domain, "source": source, "public_at": at}


SINCE = "2026-11-27"


class CoverageGapTest(unittest.TestCase):
    def test_reviewer_corrected_type_moves_a_flag_out_of_the_scam_count(self):
        labels = [label("a.top"), label("b.top"), label("c.top")]
        reviews = [risky("a.top", kind="gambling"), risky("b.top", kind="illegal_goods"), risky("c.top", kind="shop_scam")]
        got = coverage_gap(labels, [], reviews, as_of="2026-12-28", since=SINCE)
        self.assertEqual((got["d30"], got["other"], got["unreviewed"]), (1, 2, 0))

    def test_reviews_may_be_a_one_pass_iterator(self):
        got = coverage_gap([label("a.top")], [], iter([risky("a.top")]), as_of="2026-12-28", since=SINCE)
        self.assertEqual((got["d30"], got["unreviewed"]), (1, 0))

    def test_reviewer_can_move_a_gambling_flag_into_the_scam_count(self):
        got = coverage_gap([label("a.top", kind="gambling")], [], [risky("a.top", kind="fraud")],
                           as_of="2026-12-28", since=SINCE)
        self.assertEqual((got["d30"], got["other"]), (1, 0))

    def test_counts_confirmed_scam_still_unblocked_after_30_days(self):
        got = coverage_gap([label("a.top")], [], [risky("a.top")], as_of="2026-12-28", since=SINCE)
        self.assertEqual((got["d30"], got["d60"], got["young"]), (1, 0, 0))

    def test_counts_60_days_separately(self):
        got = coverage_gap([label("a.top")], [], [risky("a.top")], as_of="2027-01-27", since=SINCE)
        self.assertEqual((got["d30"], got["d60"]), (1, 1))

    def test_flag_younger_than_30_days_waits(self):
        got = coverage_gap([label("a.top")], [], [risky("a.top")], as_of="2026-12-27", since=SINCE)
        self.assertEqual((got["d30"], got["young"]), (0, 1))

    def test_blocked_by_safe_browsing_or_isp_within_window_is_not_a_gap(self):
        labels = [label("a.top"), label("b.top")]
        events = [event("a.top", "safebrowsing", "2026-12-10"), event("b.top", "isp", "2026-12-20")]
        got = coverage_gap(labels, events, [risky("a.top"), risky("b.top")], as_of="2027-01-27", since=SINCE)
        self.assertEqual((got["d30"], got["blocked"]), (0, 2))

    def test_block_after_30_days_still_counts_for_30_but_not_60(self):
        events = [event("a.top", "safebrowsing", "2027-01-05")]
        got = coverage_gap([label("a.top")], events, [risky("a.top")], as_of="2027-01-27", since=SINCE)
        self.assertEqual((got["d30"], got["d60"]), (1, 0))

    def test_other_lists_do_not_count_as_blocked(self):
        events = [event("a.top", "tw165", "2026-12-01")]
        got = coverage_gap([label("a.top")], events, [risky("a.top")], as_of="2026-12-28", since=SINCE)
        self.assertEqual(got["d30"], 1)

    def test_needs_a_risky_human_verdict(self):
        labels = [label("a.top"), label("b.top"), label("c.top")]
        reviews = [risky("a.top", verdict="benign"), risky("b.top", verdict="unsure")]
        got = coverage_gap(labels, [], reviews, as_of="2026-12-28", since=SINCE)
        self.assertEqual((got["d30"], got["unreviewed"]), (0, 1))

    def test_gambling_and_adult_are_counted_apart(self):
        labels = [label("a.top", "gambling"), label("b.top", "adult"), label("c.top", "false_ad"),
                  label("d.top", "phishing"), label("e.top", "shop_scam")]
        reviews = [risky(d) for d in ("a.top", "b.top", "c.top", "d.top", "e.top")]
        got = coverage_gap(labels, [], reviews, as_of="2026-12-28", since=SINCE)
        self.assertEqual((got["d30"], got["other"]), (3, 2))

    def test_ignores_public_flags_and_flags_before_method_change(self):
        labels = [label("a.top", public="true"), label("b.top", detected="2026-11-26")]
        reviews = [risky("a.top"), risky("b.top", detected="2026-11-26")]
        got = coverage_gap(labels, [], reviews, as_of="2027-01-27", since=SINCE)
        self.assertEqual((got["d30"], got["young"]), (0, 0))

    def test_label_domain_case_and_spaces_still_match_the_review(self):
        got = coverage_gap([label(" A.top ", detected="2026-11-28 ")], [], [risky("a.top")],
                           as_of="2026-12-28", since=SINCE)
        self.assertEqual((got["d30"], got["unreviewed"]), (1, 0))


class GapRowTest(unittest.TestCase):
    def test_collecting_below_threshold(self):
        row = render_gap_row({"d30": 2, "d60": 1, "young": 5, "blocked": 0, "unreviewed": 3, "other": 22})
        self.assertIn("Confirmed scam flags still unblocked 30 days later", row)
        self.assertIn("≥ 30", row)
        self.assertIn("Collecting", row)
        self.assertIn("2 so far (1 still unblocked at 60 days)", row)
        self.assertIn("5 more not yet 30 days old", row)
        self.assertIn("3 waiting for review", row)
        self.assertIn("22 gambling, adult and illegal-goods flags not counted", row)

    def test_met_at_threshold(self):
        row = render_gap_row({"d30": 30, "d60": 10, "young": 0, "blocked": 4, "unreviewed": 0, "other": 0})
        self.assertIn("Met", row)
        self.assertIn("4 later blocked", row)
        self.assertNotIn("not counted", row)


class ApplyGapTest(unittest.TestCase):
    PAGE = "<!-- auto:gap-row -->old<!-- /auto:gap-row -->"

    def test_fills_the_row(self):
        from progress_page import apply_gap
        page = apply_gap(self.PAGE, [label("a.top")], [], [risky("a.top")], "2026-12-28")
        self.assertIn("1 so far", page)
        self.assertNotIn("old", page)

    def test_keeps_the_row_when_a_date_is_malformed(self):
        from progress_page import apply_gap
        bad = [label("a.top", detected="not-a-date")]
        self.assertEqual(apply_gap(self.PAGE, bad, [], [risky("a.top", detected="not-a-date")], "2026-12-28"),
                         self.PAGE)

    def test_keeps_the_row_when_reviews_are_unreadable(self):
        from progress_page import apply_gap
        self.assertEqual(apply_gap(self.PAGE, [label("a.top")], [], None, "2026-12-28"), self.PAGE)


if __name__ == "__main__":
    unittest.main()
