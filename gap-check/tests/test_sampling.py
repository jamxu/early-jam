import unittest

from gapcheck.sampling import (SAMPLE_MIN, draw, is_sampled, sample_size, scam_confirmed, split_reviews,
                               stratum_sizes, weighted)


def flag(domain, risk_type, detected_at="2026-12-20"):
    return {"domain": domain, "risk_type": risk_type, "detected_at": detected_at}


def review(domain, verdict, risk_type="", detected_at="2026-12-20"):
    return {"domain": domain, "detected_at": detected_at, "verdict": verdict, "reviewed_by": "jamxu",
            "reviewed_at": "2026-12-26", "risk_type": risk_type}


SCAM_TYPES = ("phishing", "fraud", "shop_scam", "false_ad")


class TestSampleSize(unittest.TestCase):
    def test_ten_percent_rounded_up_with_a_floor_of_five(self):
        self.assertEqual([sample_size(n) for n in (0, 3, 5, 20, 51, 714)], [0, 3, 5, 5, 6, 72])

    def test_only_gambling_adult_and_illegal_goods_are_sampled(self):
        self.assertEqual([t for t in ("gambling", "adult", "illegal_goods") if is_sampled(t)], ["gambling", "adult", "illegal_goods"])
        self.assertFalse(any(is_sampled(t) for t in SCAM_TYPES + ("gore", "malware", "")))


class TestDraw(unittest.TestCase):
    def test_every_scam_type_flag_goes_to_review(self):
        rows = [flag(f"s{i}.top", t) for i, t in enumerate(SCAM_TYPES * 30)]
        picked, skipped = draw(rows, "2026-12-26")
        self.assertEqual(len(picked), 120)
        self.assertEqual(skipped, [])

    def test_gore_and_unknown_types_are_reviewed_in_full(self):
        picked, skipped = draw([flag("g.top", "gore"), flag("m.top", "malware")], "2026-12-26")
        self.assertEqual(len(picked), 2)

    def test_each_sampled_type_gets_its_own_share(self):
        rows = [flag(f"g{i}.top", "gambling") for i in range(100)] + [flag(f"a{i}.top", "adult") for i in range(20)]
        picked, skipped = draw(rows, "2026-12-26")
        kinds = [r["risk_type"] for r in picked]
        self.assertEqual((kinds.count("gambling"), kinds.count("adult")), (10, SAMPLE_MIN))
        self.assertEqual(len(skipped), 105)

    def test_same_input_same_draw_but_the_seed_changes_it(self):
        rows = [flag(f"g{i}.top", "gambling") for i in range(100)]
        first = [r["domain"] for r in draw(rows, "2026-12-26")[0]]
        self.assertEqual(first, [r["domain"] for r in draw(list(reversed(rows)), "2026-12-26")[0]])
        self.assertNotEqual(first, [r["domain"] for r in draw(rows, "2026-12-27")[0]])

    def test_scam_types_come_first(self):
        picked, _ = draw([flag("g.top", "gambling"), flag("f.top", "fraud")], "2026-12-26")
        self.assertEqual([r["domain"] for r in picked], ["f.top", "g.top"])

    def test_input_is_not_changed(self):
        rows = [flag("g.top", "gambling")]
        draw(rows, "2026-12-26")
        self.assertEqual(rows, [flag("g.top", "gambling")])


class TestStrata(unittest.TestCase):
    LABELS = [flag("f.top", "fraud"), flag("p.top", "phishing"), flag("g1.top", "gambling"),
              flag("g2.top", "gambling"), flag("g3.top", "gambling"), flag("a.top", "adult")]

    def test_reviews_split_by_the_type_flagged_not_the_corrected_type(self):
        reviews = [review("f.top", "risky", "gambling"), review("g1.top", "risky"), review("p.top", "benign")]
        full, sampled = split_reviews(self.LABELS, reviews)
        self.assertEqual(sorted(r["domain"] for r in full), ["f.top", "p.top"])
        self.assertEqual([r["domain"] for r in sampled], ["g1.top"])

    def test_stratum_sizes_count_every_flag(self):
        self.assertEqual(stratum_sizes(self.LABELS), (2, 4))

    def test_scam_confirmed_uses_the_corrected_type(self):
        reviews = [review("f.top", "risky", "gambling"), review("p.top", "risky"), review("x.top", "benign")]
        labels = self.LABELS + [flag("x.top", "fraud")]
        self.assertEqual(scam_confirmed(labels, reviews), 1)

    def test_weighted_precision_weights_each_group_by_its_flag_count(self):
        full = {"n": 10, "precision": 0.5}
        sampled = {"n": 5, "precision": 1.0}
        self.assertAlmostEqual(weighted(full, sampled, (100, 300)), (100 * 0.5 + 300 * 1.0) / 400)

    def test_weighted_skips_a_group_with_no_reviews(self):
        self.assertEqual(weighted({"n": 10, "precision": 0.8}, {"n": 0, "precision": None}, (100, 300)), 0.8)
        self.assertIsNone(weighted({"n": 0, "precision": None}, {"n": 0, "precision": None}, (1, 1)))


if __name__ == "__main__":
    unittest.main()
