import unittest

from gapcheck.nrdscore import explain, features, fit, score, split_name


class TestSplitName(unittest.TestCase):
    def test_splits_label_and_tld(self):
        self.assertEqual(split_name("tw-xit.shop"), ("tw-xit", "shop"))

    def test_keeps_second_level_suffix_in_tld(self):
        self.assertEqual(split_name("abc.com.tw"), ("abc", "com.tw"))


class TestFeatures(unittest.TestCase):
    def test_tld_is_a_feature(self):
        self.assertIn("tld=shop", features("tw-xit.shop"))

    def test_tw_token_detected(self):
        self.assertIn("tw_token", features("tw-rzz.shop"))
        self.assertIn("tw_token", features("1a711tw48.online"))

    def test_tw_inside_word_is_not_token(self):
        self.assertNotIn("tw_token", features("network.com"))

    def test_brand_keyword_detected(self):
        self.assertIn("brand", features("myship-711-com-tw-abc.shop"))
        self.assertIn("brand", features("fetc-twegov.com"))

    def test_gov_keyword_detected(self):
        self.assertIn("gov", features("fetc-twegov.com"))

    def test_com_tw_imitation(self):
        self.assertIn("com_tw_imitation", features("myship-711-com-tw-abc.shop"))

    def test_hyphen_counts(self):
        self.assertIn("hyphen", features("a-b.com"))
        self.assertIn("hyphen2", features("a-b-c.com"))
        self.assertNotIn("hyphen", features("ab.com"))

    def test_letter_digit_mix(self):
        self.assertIn("letter_digit_mix", features("ab12cd.top"))
        self.assertNotIn("letter_digit_mix", features("abcd.top"))

    def test_consonant_run(self):
        self.assertIn("consonant_run4", features("xkqzt.shop"))
        self.assertNotIn("consonant_run4", features("banana.shop"))

    def test_length_bucket(self):
        self.assertIn("len<=6", features("abc.shop"))
        self.assertIn("len>=16", features("abcdefghijklmnop.shop"))


class TestFitAndScore(unittest.TestCase):
    def setUp(self):
        pos = ["tw-aaa.shop", "tw-bbb.shop", "tw-ccc.shop"]
        neg = ["coffee.com", "bakery.com", "tw-real.com", "garden.shop"]
        self.model = fit(pos, neg)

    def test_scam_like_scores_higher(self):
        self.assertGreater(score("tw-zzz.shop", self.model), score("florist.com", self.model))

    def test_unseen_feature_contributes_zero(self):
        self.assertEqual(self.model.get("tld=unseen", 0.0), 0.0)
        self.assertEqual(score("x.unseen", self.model), sum(
            self.model.get(f, 0.0) for f in features("x.unseen")))

    def test_explain_lists_contributions(self):
        parts = dict(explain("tw-zzz.shop", self.model))
        self.assertIn("tw_token", parts)
        self.assertGreater(parts["tw_token"], 0)


if __name__ == "__main__":
    unittest.main()
