"""進度頁頂端結論與第 05 節前四列：每天由試辦資料重算，不再手寫。"""
import unittest

from gapcheck.findings import coverage, render_answer, render_findings_rows, verdicts


def flag(domain, kind, day="2026-11-28", public=False):
    return {"domain": domain, "risk_type": kind, "detected_at": day, "public_at_detection": str(public).lower()}


LABELS = [
    flag("old.top", "fraud", day="2026-11-25"),  # 改方法前，不算
    flag("p1.top", "phishing", public=True), flag("p2.top", "phishing", public=True),
    flag("g1.top", "gambling"), flag("g2.top", "gambling", day="2026-11-29"), flag("a1.top", "adult"),
    flag("s1.top", "shop_scam", day="2026-11-30"),
]
REVIEWS = [{"domain": "g1.top", "detected_at": "2026-11-28", "verdict": "risky"},
           {"domain": "s1.top", "detected_at": "2026-11-30", "verdict": "benign"},
           {"domain": "p1.top", "detected_at": "2026-11-28", "verdict": "risky"}]
NO_LEAD = {"n": 0, "median": None, "by_source": {}}
def grp(kind, before=0, later=(), flags=None, comparator="Safe Browsing and phishing lists"):
    later = list(later)
    return {"type": kind, "comparator": comparator, "before": before, "later": later,
            "flags": before + len(later) if flags is None else flags, "unlisted": 0}


NOT_YET = [grp("Phishing", before=51), grp("Fraud and scam shops", flags=3, comparator="Taiwan 165")]
SOME = [grp("Phishing", before=48, later=[1, 2, 3])]
SHARE_MET = [grp("Phishing", before=34, later=[1] * 16)]
PREC_MET = {"n": 54, "risky": 53, "unsure": 1, "precision": 0.98, "lower": 0.90}


class TestCoverage(unittest.TestCase):
    def setUp(self):
        self.c = coverage(LABELS, REVIEWS, since="2026-11-27")

    def test_counts_only_flags_since_the_method_change(self):
        self.assertEqual((self.c["total"], self.c["days"]), (6, 3))

    def test_splits_unblocked_flags_and_the_scams_jam_aims_at(self):
        self.assertEqual(self.c["open"], 4)
        self.assertEqual(self.c["aimed"], 1)  # 只有 scam shop
        self.assertEqual(dict(self.c["kinds"]), {"gambling": 2, "adult": 1, "shop_scam": 1})

    def test_reviews_count_only_unblocked_flags(self):
        self.assertEqual(dict(self.c["verdicts"]), {"risky": 1, "benign": 1})

    def test_phishing_already_public(self):
        self.assertEqual(self.c["phishing"], (2, 2))


class TestVerdicts(unittest.TestCase):
    def setUp(self):
        self.c = coverage(LABELS, REVIEWS, since="2026-11-27")

    def test_no_lead_and_no_earlier_flag_is_not_yet(self):
        self.assertEqual(verdicts(NOT_YET, NO_LEAD, PREC_MET, self.c)["earlier"], "Not yet")

    def test_some_earlier_flags_below_target_are_early_signs(self):
        self.assertEqual(verdicts(SOME, NO_LEAD, PREC_MET, self.c)["earlier"], "Early signs")

    def test_share_target_met_on_enough_samples_is_yes(self):
        self.assertEqual(verdicts(SHARE_MET, NO_LEAD, PREC_MET, self.c)["earlier"], "Yes")
        self.assertEqual(verdicts(NOT_YET, {"n": 30, "median": 8, "by_source": {}}, PREC_MET, self.c)["earlier"], "Yes")

    def test_coverage_is_partly_when_few_unblocked_flags_are_scams(self):
        self.assertEqual(verdicts(NOT_YET, NO_LEAD, PREC_MET, self.c)["coverage"], "Partly")

    def test_precision_follows_the_lower_bound_and_sample_size(self):
        self.assertEqual(verdicts(NOT_YET, NO_LEAD, PREC_MET, self.c)["precision"], "Met")
        low = {**PREC_MET, "lower": 0.6}
        self.assertEqual(verdicts(NOT_YET, NO_LEAD, low, self.c)["precision"], "Below target")
        few = {**PREC_MET, "n": 10}
        self.assertEqual(verdicts(NOT_YET, NO_LEAD, few, self.c)["precision"], "Collecting")


class TestEdgeCases(unittest.TestCase):
    def test_no_flags_since_the_method_change_is_collecting_not_no(self):
        c = coverage(LABELS[:1], [], since="2026-11-27")
        self.assertEqual(verdicts([], NO_LEAD, PREC_MET, c)["coverage"], "Collecting")
        html = render_answer([], NO_LEAD, PREC_MET, c, as_of="2026-12-02")
        self.assertIn("No flags with site evidence yet", html)
        self.assertNotIn("every flag was already", html)

    def test_lead_target_alone_names_the_lead_target(self):
        c = coverage(LABELS, REVIEWS, since="2026-11-27")
        lead = {"n": 30, "median": 8, "by_source": {"tw165": 30}}
        html = render_answer(NOT_YET, lead, PREC_MET, c, as_of="2026-12-02")
        self.assertIn("meets the median lead target", html)
        self.assertNotIn("Earlier than Safe Browsing", html)


class TestRender(unittest.TestCase):
    def setUp(self):
        self.c = coverage(LABELS, REVIEWS, since="2026-11-27")

    def test_answer_states_date_numbers_and_verdicts(self):
        html = render_answer(NOT_YET, NO_LEAD, PREC_MET, self.c, as_of="2026-12-02")
        self.assertIn("Status on 2026-12-02", html)
        self.assertIn('class="figure"><b>Not yet</b>', html)
        self.assertIn("Earlier than the list for each type", html)
        self.assertIn("Phishing: Safe Browsing and phishing lists had all 51 before JamBrowser.", html)
        self.assertIn("Fraud and scam shops: Taiwan 165 has not blocked any of JamBrowser's 3 flags", html)
        self.assertIn("<b>Partly</b>", html)
        self.assertIn("4 of JamBrowser's 6 flags", html)
        self.assertIn("<b>Met</b>", html)
        self.assertIn("53 of 54", html)

    def test_coverage_is_the_main_claim_and_comes_first(self):
        html = render_answer(NOT_YET, NO_LEAD, PREC_MET, self.c, as_of="2026-12-02")
        self.assertLess(html.index("Wider coverage"), html.index("Earlier than the list for each type"))
        self.assertIn('class="figure lead open"><b>Partly</b>', html)
        self.assertIn("This is JamBrowser's main claim", html.split("Earlier than the list")[0])
        self.assertIn("Speed is tracked, not JamBrowser's main claim", html)

    def test_gambling_alone_meeting_the_share_target_is_not_yes(self):
        gambling = [grp("Gambling and adult", before=20, later=[1] * 10, comparator="Taiwan ISP DNS")]
        self.assertEqual(verdicts(gambling, NO_LEAD, PREC_MET, self.c)["earlier"], "Early signs")

    def test_waiting_for_a_monthly_list_says_so(self):
        waiting = [grp("Phishing", before=51),
                   {**grp("Fraud and scam shops", flags=3, comparator="Taiwan 165"), "waiting": True, "latest": "2026-10-01"}]
        html = render_answer(waiting, NO_LEAD, PREC_MET, self.c, as_of="2026-12-03")
        self.assertIn("Fraud and scam shops: waiting for Taiwan 165's next list (latest covers October 2026).", html)
        self.assertIn("first real test when that list comes out", html)

    def test_share_target_names_the_type(self):
        html = render_answer(SHARE_MET, NO_LEAD, PREC_MET, self.c, as_of="2026-12-02")
        self.assertIn("meets the 30% share target for phishing", html)

    def test_yes_is_not_shown_as_open(self):
        html = render_answer(SHARE_MET, NO_LEAD, PREC_MET, self.c, as_of="2026-12-02")
        self.assertIn('class="figure"><b>Yes</b>', html)

    def test_findings_rows(self):
        lead = {"n": 2, "median": 0, "by_source": {"cert-pl": 2}}
        html = render_findings_rows(self.c, lead)
        self.assertIn("6 in 3 days", html)
        self.assertIn("Flagged by JamBrowser while neither Safe Browsing nor Taiwan ISP DNS blocked them", html)
        self.assertIn("4 of 6", html)
        self.assertIn("2 gambling, 1 adult, 1 scam shop", html)
        self.assertIn("A person has reviewed 2 of them: 1 risky, 1 not risky", html)
        self.assertIn("Precision on these: 50%, 95% lower bound 9% (1 of 2).", html)
        self.assertIn("2 of 2", html)
        self.assertIn("First picked up by 2 CERT Polska", html)
        self.assertEqual(html.count("<tr>"), 4)

    def test_findings_rows_without_any_later_listing(self):
        html = render_findings_rows(self.c, NO_LEAD)
        self.assertIn("None yet", html)


if __name__ == "__main__":
    unittest.main()
