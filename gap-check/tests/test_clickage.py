import unittest
from datetime import date

from gapcheck.clickage import age_days, age_shares, no_rdap_tlds, stratified_sample


RANKED = [(i, f"d{i}.com") for i in range(1, 101)]
STRATA = [("1-10", 1, 10, 3), ("11-100", 11, 100, 5)]


class TestStratifiedSample(unittest.TestCase):
    def test_draws_requested_count_per_stratum(self):
        out = stratified_sample(RANKED, STRATA, seed=1)
        self.assertEqual([s for _, _, s in out].count("1-10"), 3)
        self.assertEqual([s for _, _, s in out].count("11-100"), 5)

    def test_keeps_ranks_inside_stratum_bounds(self):
        out = stratified_sample(RANKED, STRATA, seed=1)
        self.assertTrue(all(1 <= r <= 10 for r, _, s in out if s == "1-10"))
        self.assertTrue(all(11 <= r <= 100 for r, _, s in out if s == "11-100"))

    def test_is_deterministic_for_same_seed(self):
        self.assertEqual(stratified_sample(RANKED, STRATA, 7), stratified_sample(RANKED, STRATA, 7))

    def test_caps_at_stratum_size(self):
        out = stratified_sample(RANKED, [("1-10", 1, 10, 50)], seed=1)
        self.assertEqual(len(out), 10)

    def test_sorted_by_rank(self):
        ranks = [r for r, _, _ in stratified_sample(RANKED, STRATA, 3)]
        self.assertEqual(ranks, sorted(ranks))


class TestAgeDays(unittest.TestCase):
    def test_counts_days_since_registration(self):
        self.assertEqual(age_days(date(2026, 11, 1), date(2026, 11, 23)), 22)


class TestAgeShares(unittest.TestCase):
    def test_share_strictly_under_each_threshold(self):
        shares = age_shares([10, 30, 59, 400], thresholds=(30, 60, 365))
        self.assertEqual(shares, {30: 0.25, 60: 0.75, 365: 0.75})

    def test_empty_ages_give_none(self):
        self.assertEqual(age_shares([], thresholds=(30,)), {30: None})


class TestNoRdapTlds(unittest.TestCase):
    def test_counts_tlds_of_404_rows(self):
        rows = [("a.de", "error 404"), ("b.de", "error 404"), ("c.io", "error 404"), ("d.com", "ok")]
        self.assertEqual(no_rdap_tlds(rows), [("de", 2), ("io", 1)])


if __name__ == "__main__":
    unittest.main()
