"""人工審核回填：讀審核檔、回填 labels.csv、算精確率與 Wilson 95% 下限。"""
import unittest

from gapcheck.review import backfill, corrected_labels, flagged_reviews, human_reviews, precision, retyped, wilson_lower


def new_row(domain, verdict, by="jamxu", at="2026-11-30", detected="2026-11-27"):
    return {"domain": domain, "detected_at": detected, "review_verdict": verdict, "review_risk_type": "",
            "reviewed_by": by, "reviewed_at": at}


def old_row(domain, risk_type, by="", detected="2026-11-24"):
    return {"domain": domain, "detected_at": detected, "review_risk_type": risk_type, "reviewed_by": by,
            "reviewed_at": "", "review_note": "AI 初判：…"}


def label(domain, detected):
    return {"domain": domain, "detected_at": detected, "risk_type": "fraud", "reviewed_by": "", "reviewed_at": ""}


class TestHumanReviews(unittest.TestCase):
    def test_new_format_uses_verdict_and_needs_a_reviewer(self):
        got = human_reviews([new_row("a.top", "risky"), new_row("b.top", "risky", by=""), new_row("c.top", "")])
        self.assertEqual([(r["domain"], r["verdict"]) for r in got], [("a.top", "risky")])

    def test_old_format_maps_risk_type_and_ignores_ai_prefill(self):
        rows = [old_row("a.top", "gambling", by="jamxu"), old_row("b.top", "benign", by="jamxu"),
                old_row("c.top", "phishing"), old_row("d.top", "unsure", by="jamxu")]
        self.assertEqual([r["verdict"] for r in human_reviews(rows)], ["risky", "benign", "unsure"])

    def test_verdict_is_case_and_space_insensitive_and_rejects_unknown_values(self):
        got = human_reviews([new_row("a.top", " Risky "), new_row("b.top", "maybe")])
        self.assertEqual([r["verdict"] for r in got], ["risky"])

    def test_same_flag_reviewed_twice_keeps_the_last_review(self):
        got = human_reviews([new_row("a.top", "risky"), new_row("A.top ", "benign")])
        self.assertEqual([(r["domain"], r["verdict"]) for r in got], [("a.top", "benign")])

    def test_short_or_blank_rows_are_skipped_not_crashing(self):
        rows = [{"domain": "a.top", "detected_at": None, "review_verdict": "risky", "reviewed_by": "jamxu"},
                {"domain": None, "detected_at": "2026-11-27", "review_verdict": None, "reviewed_by": None}]
        self.assertEqual(human_reviews(rows), [])

    def test_missing_review_date_falls_back_to_today(self):
        got = human_reviews([new_row("a.top", "benign", at="")], today="2026-12-01")
        self.assertEqual(got[0]["reviewed_at"], "2026-12-01")


class TestCorrectedType(unittest.TestCase):
    def test_new_format_carries_a_corrected_risk_type(self):
        row = {**new_row("a.top", "risky"), "review_risk_type": " Gambling "}
        self.assertEqual(human_reviews([row])[0]["risk_type"], "gambling")

    def test_blank_or_unknown_corrected_type_is_empty(self):
        rows = [new_row("a.top", "risky"), {**new_row("b.top", "risky"), "review_risk_type": "casino"}]
        self.assertEqual([r["risk_type"] for r in human_reviews(rows)], ["", ""])

    def test_old_format_risk_type_is_also_the_corrected_type(self):
        rows = [old_row("a.top", "gambling", by="jamxu"), old_row("b.top", "benign", by="jamxu")]
        self.assertEqual([r["risk_type"] for r in human_reviews(rows)], ["gambling", ""])

    def test_retyped_replaces_the_flag_type_without_touching_input(self):
        labels = [label("a.top", "2026-12-01"), label("b.top", "2026-12-01")]
        reviews = [{"domain": "a.top", "detected_at": "2026-12-01", "verdict": "risky", "risk_type": "illegal_goods"},
                   {"domain": "b.top", "detected_at": "2026-12-01", "verdict": "risky", "risk_type": ""}]
        got = retyped(labels, reviews)
        self.assertEqual([r["risk_type"] for r in got], ["illegal_goods", "fraud"])
        self.assertEqual(labels[0]["risk_type"], "fraud")

    def test_retyped_matches_on_domain_and_flag_date(self):
        reviews = [{"domain": "a.top", "detected_at": "2026-12-02", "verdict": "risky", "risk_type": "gambling"}]
        self.assertEqual(retyped([label(" A.top ", "2026-12-01")], reviews)[0]["risk_type"], "fraud")

    def test_reviews_without_a_type_key_leave_labels_alone(self):
        reviews = [{"domain": "a.top", "detected_at": "2026-12-01", "verdict": "risky"}]
        self.assertEqual(retyped([label("a.top", "2026-12-01")], reviews)[0]["risk_type"], "fraud")


    def test_corrected_labels_from_review_rows(self):
        reviews = human_reviews([{**new_row("a.top", "risky", detected="2026-12-01"), "review_risk_type": "gambling"}])
        got = corrected_labels([label("a.top", "2026-12-01")], reviews)
        self.assertEqual(got[0]["risk_type"], "gambling")

    def test_unreadable_reviews_keep_flag_types(self):
        self.assertEqual(corrected_labels([label("a.top", "2026-12-01")], None)[0]["risk_type"], "fraud")


class TestBackfill(unittest.TestCase):
    def test_fills_matching_domain_and_date_without_touching_input(self):
        labels = [label("a.top", "2026-11-27"), label("a.top", "2026-11-24"), label("b.top", "2026-11-27")]
        out, unmatched = backfill(labels, human_reviews([new_row("a.top", "risky"), new_row("zz.top", "risky")]))
        self.assertEqual([(r["reviewed_by"], r["reviewed_at"]) for r in out],
                         [("jamxu", "2026-11-30"), ("", ""), ("", "")])
        self.assertEqual(labels[0]["reviewed_by"], "")
        self.assertEqual(unmatched, ["zz.top"])

    def test_undated_review_keeps_the_date_already_backfilled(self):
        """NAS 每天回填：審核檔沒寫日期時，不可每天把已回填的日期改成當天。"""
        filled = {**label("a.top", "2026-11-27"), "reviewed_by": "jamxu", "reviewed_at": "2026-11-30"}
        out, _ = backfill([filled, label("b.top", "2026-11-27")],
                          human_reviews([new_row("a.top", "risky", at=""), new_row("b.top", "risky", at="")]),
                          today="2026-12-01")
        self.assertEqual([r["reviewed_at"] for r in out], ["2026-11-30", "2026-12-01"])

    def test_dated_review_or_new_reviewer_replaces_the_old_date(self):
        filled = {**label("a.top", "2026-11-27"), "reviewed_by": "other", "reviewed_at": "2026-11-28"}
        out, _ = backfill([filled, {**filled, "detected_at": "2026-11-24"}],
                          human_reviews([new_row("a.top", "risky", at=""),
                                         new_row("a.top", "risky", at="2026-11-29", detected="2026-11-24")]),
                          today="2026-12-01")
        self.assertEqual([r["reviewed_at"] for r in out], ["2026-12-01", "2026-11-29"])

    def test_matching_ignores_stray_spaces(self):
        labels = [label(" a.top", "2026-11-27 ")]
        out, unmatched = backfill(labels, human_reviews([new_row("a.top", "risky", detected=" 2026-11-27")]))
        self.assertEqual((out[0]["reviewed_by"], unmatched), ("jamxu", []))

    def test_flagged_reviews_keeps_only_reviews_of_our_flags(self):
        reviews = human_reviews([new_row("a.top", "risky"), new_row("zz.top", "risky")])
        self.assertEqual([r["domain"] for r in flagged_reviews([label("A.top", "2026-11-27")], reviews)], ["a.top"])


class TestPrecision(unittest.TestCase):
    def test_counts_risky_over_risky_plus_benign_and_reports_unsure(self):
        reviews = human_reviews([new_row("a.top", "risky"), new_row("b.top", "risky"),
                                 new_row("c.top", "benign"), new_row("d.top", "unsure")])
        s = precision(reviews)
        self.assertEqual((s["n"], s["risky"], s["unsure"]), (3, 2, 1))
        self.assertAlmostEqual(s["precision"], 2 / 3)
        self.assertLess(s["lower"], s["precision"])

    def test_no_reviews(self):
        s = precision([])
        self.assertEqual((s["n"], s["precision"], s["lower"]), (0, None, None))

    def test_wilson_lower_bound_known_values(self):
        self.assertAlmostEqual(wilson_lower(20, 20), 0.8389, places=3)
        self.assertAlmostEqual(wilson_lower(0, 20), 0.0, places=6)
        self.assertAlmostEqual(wilson_lower(35, 50), 0.5625, places=3)


if __name__ == "__main__":
    unittest.main()
