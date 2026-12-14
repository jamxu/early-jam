import unittest

from gapcheck.family import families, skeleton


class TestSkeleton(unittest.TestCase):
    def test_abstracts_letters_and_digits(self):
        self.assertEqual(skeleton("word1018.shop"), "a4d4.shop")
        self.assertEqual(skeleton("email1121.shop"), "a5d4.shop")

    def test_keeps_taiwan_keywords(self):
        self.assertEqual(skeleton("tw-xit.shop"), "tw-a3.shop")
        self.assertEqual(skeleton("tw-rzz.shop"), skeleton("tw-xit.shop"))

    def test_keeps_brand_substring_tokens(self):
        self.assertEqual(skeleton("myship-711-com-tw-abc.shop"), "myship-711-com-tw-a3.shop")


class TestFamilies(unittest.TestCase):
    def test_keeps_patterns_with_enough_members_and_no_negative_hit(self):
        pos = ["tw-aaa.shop", "tw-bbb.shop", "word1018.shop", "word2018.shop", "solo.top"]
        neg = ["cafe1234.shop"]  # a4d4.shop 也出現在正常網域 → 不可當家族規則
        self.assertEqual(families(pos, neg, min_members=2), {"tw-a3.shop"})


if __name__ == "__main__":
    unittest.main()
