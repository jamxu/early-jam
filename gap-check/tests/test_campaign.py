"""同批網域擴散：同註冊日、同 TLD、同名稱型態，且有 ≥2 個確認種子的群，其餘網域列為候選。"""
import unittest

from gapcheck.campaign import promoted_note, seeds, shape, siblings


def label(domain: str, source: str) -> dict:
    return {"domain": domain, "source": source}


class TestShape(unittest.TestCase):
    def test_letters_digits_and_tld(self):
        self.assertEqual(shape("abcdef.asia"), "asia/aaaaaa")
        self.assertEqual(shape("ab12-c.com.tw"), "com.tw/aa99-a")
        self.assertEqual(shape("ABC.Top"), "top/aaa")

    def test_length_matters(self):
        self.assertNotEqual(shape("abcde.asia"), shape("abcdef.asia"))


class TestSeeds(unittest.TestCase):
    def test_only_safe_browsing_and_page_evidence(self):
        rows = [label("a.asia", "safebrowsing"), label("b.asia", "page"),
                label("c.asia", "nrdscore"), label("d.asia", "keyword")]
        self.assertEqual(seeds(rows), ["a.asia", "b.asia"])


DAY = ["aaaaaa.asia", "bbbbbb.asia", "cccccc.asia", "dddddd.asia",  # 群 asia/aaaaaa：2 種子
       "eeeee.asia", "fffff.asia",  # 群 asia/aaaaa：只有 1 種子
       "gggggg.com", "hhhhhh.com"]  # 不同 TLD


class TestSiblings(unittest.TestCase):
    def test_group_with_two_seeds_spreads(self):
        got = siblings(DAY, ["aaaaaa.asia", "bbbbbb.asia", "eeeee.asia"], set())
        self.assertEqual(got, [("cccccc.asia", "asia/aaaaaa"), ("dddddd.asia", "asia/aaaaaa")])

    def test_single_seed_does_not_spread(self):
        self.assertEqual(siblings(DAY, ["eeeee.asia"], set()), [])

    def test_excluded_domains_are_skipped(self):
        got = siblings(DAY, ["aaaaaa.asia", "bbbbbb.asia"], {"cccccc.asia"})
        self.assertEqual(got, [("dddddd.asia", "asia/aaaaaa")])

    def test_large_group_is_too_generic(self):
        got = siblings(DAY, ["aaaaaa.asia", "bbbbbb.asia"], set(), max_group=3)
        self.assertEqual(got, [])

    def test_daily_limit_prefers_groups_with_more_seeds(self):
        day = DAY + ["iiiii.asia", "jjjjjj.asia"]
        got = siblings(day, ["aaaaaa.asia", "bbbbbb.asia", "jjjjjj.asia", "eeeee.asia", "fffff.asia"], set(),
                       limit=2)
        self.assertEqual([s for _, s in got], ["asia/aaaaaa", "asia/aaaaaa"])

    def test_seeds_outside_the_day_list_are_ignored(self):
        self.assertEqual(siblings(DAY, ["zzzzzz.asia", "yyyyyy.asia"], set()), [])


class TestPromotedNote(unittest.TestCase):
    def test_counts_campaign_promotions_and_days(self):
        old = [{"domain": "x.asia", "first_seen": "2026-11-25", "seed": "asia/a"},
               {"domain": "y.asia", "first_seen": "2026-11-26", "seed": "asia/a"},
               {"domain": "z.top", "first_seen": "2026-11-26", "seed": ""}]
        rows = [label("x.asia", "safebrowsing"), label("y.asia", "page"), label("z.top", "safebrowsing")]
        self.assertEqual(promoted_note(old, rows, "2026-11-28"),
                         "擴散候選轉標記 2 筆，其中 Safe Browsing 1 筆（列入後 3 天）")

    def test_none(self):
        self.assertEqual(promoted_note([], [], "2026-11-28"), "擴散候選轉標記 0 筆")


if __name__ == "__main__":
    unittest.main()
