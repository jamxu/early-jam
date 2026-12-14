import unittest

from gapcheck.candidates import CANDIDATE_FIELDS, new_rows, pending


def cand(domain: str, first_seen: str, score: str = "4.50") -> dict:
    return {"domain": domain, "score": score, "first_seen": first_seen}


class TestPending(unittest.TestCase):
    def test_keeps_recent_unlabeled_candidates(self):
        rows = [cand("old.top", "2026-11-10"), cand("a.top", "2026-11-20", "4.80"), cand("b.top", "2026-11-25"),
                cand("done.top", "2026-11-25"), cand("today.top", "2026-11-26")]
        got = pending(rows, {"done.top"}, "2026-11-26", 14)
        self.assertEqual(got, {"a.top": ("2026-11-20", 4.8), "b.top": ("2026-11-25", 4.5)})

    def test_boundary_day_is_included(self):
        self.assertIn("a.top", pending([cand("a.top", "2026-11-12")], set(), "2026-11-26", 14))
        self.assertNotIn("a.top", pending([cand("a.top", "2026-11-11")], set(), "2026-11-26", 14))


class TestNewRows(unittest.TestCase):
    def test_rows_use_candidate_fields(self):
        rows = new_rows([("a.top", 4.567)], "2026-11-26")
        self.assertEqual(rows, [{"domain": "a.top", "score": "4.57", "first_seen": "2026-11-26", "seed": ""}])
        self.assertEqual(list(rows[0]), CANDIDATE_FIELDS)

    def test_campaign_rows_record_their_group(self):
        rows = new_rows([("a.asia", 1.2)], "2026-11-26", {"a.asia": "asia/a"})
        self.assertEqual(rows[0]["seed"], "asia/a")


if __name__ == "__main__":
    unittest.main()
