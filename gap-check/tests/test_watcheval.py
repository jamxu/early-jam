import unittest

from gapcheck.watcheval import first_listed, listed_in, recall, review_sample, type_counts


def row(domain, risk="fraud", public="false", detected="2026-12-01"):
    return {"domain": domain, "risk_type": risk, "public_at_detection": public, "detected_at": detected}


class TestFirstListed(unittest.TestCase):
    def test_keeps_earliest_month_per_base_domain(self):
        rows = [("11512", "x.a.shop"), ("11511", "a.shop"), ("11512", "b.cc")]
        self.assertEqual(first_listed(rows), {"a.shop": "11511", "b.cc": "11512"})

    def test_listed_in_converts_to_iso(self):
        self.assertEqual(listed_in({"a.shop": "11511", "b.cc": "11512"}, "11512"), {"b.cc": "2026-12"})


class TestRecall(unittest.TestCase):
    def test_only_domains_seen_in_nrd_count_and_public_ones_do_not(self):
        listed = {"a.shop": "2026-12", "b.cc": "2026-12", "c.top": "2026-12", "old.com": "2026-12"}
        seen = {"a.shop", "b.cc", "c.top"}
        labels = {"a.shop": row("a.shop", detected="2026-11-25"), "b.cc": row("b.cc", public="true")}
        r = recall(listed, seen, labels)
        self.assertEqual((r["seen"], r["caught"], r["caught_private"]), (3, 2, 1))
        self.assertAlmostEqual(r["recall"], 1 / 3)
        self.assertEqual(r["leads"], [(6, 36)])  # 12/1 - 11/25 = 6，12/31 - 11/25 = 36

    def test_empty(self):
        self.assertEqual(recall({}, set(), {})["recall"], 0.0)


class TestCountsAndSample(unittest.TestCase):
    def test_type_counts(self):
        self.assertEqual(type_counts([row("a", "fraud"), row("b", "adult"), row("c", "fraud")]),
                         {"fraud": 2, "adult": 1})

    def test_review_sample_excludes_listed_and_is_deterministic(self):
        labels = [row(f"d{i}.top") for i in range(100)]
        listed = {"d0.top", "d1.top"}
        s1, s2 = review_sample(labels, listed, 50, seed=1), review_sample(labels, listed, 50, seed=1)
        self.assertEqual(len(s1), 50)
        self.assertEqual(s1, s2)
        self.assertFalse({r["domain"] for r in s1} & listed)

    def test_review_sample_smaller_than_n(self):
        self.assertEqual(len(review_sample([row("a.top")], set(), 50, seed=1)), 1)


if __name__ == "__main__":
    unittest.main()
