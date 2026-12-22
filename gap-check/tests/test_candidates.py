import unittest

from gapcheck.candidates import CANDIDATE_FIELDS, batches_until, new_rows, newest_first, pending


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


class TestNewestFirst(unittest.TestCase):
    def test_orders_by_first_seen_descending_then_domain(self):
        old = {"b.top": ("2026-12-10", 4.5), "a.top": ("2026-12-10", 4.6), "c.top": ("2026-12-12", 4.3)}
        self.assertEqual(newest_first(old), [("c.top", 4.3), ("a.top", 4.6), ("b.top", 4.5)])


class TestBatchesUntil(unittest.TestCase):
    def test_yields_batches_of_the_given_size(self):
        got = list(batches_until([1, 2, 3, 4, 5], 2, lambda: 0.0, 10.0))
        self.assertEqual(got, [[1, 2], [3, 4], [5]])

    def test_stops_starting_batches_once_the_deadline_passes(self):
        ticks = iter([0.0, 5.0, 11.0, 12.0])
        got = list(batches_until([1, 2, 3, 4, 5], 2, lambda: next(ticks), 10.0))
        self.assertEqual(got, [[1, 2], [3, 4]])

    def test_nothing_when_already_past_the_deadline(self):
        self.assertEqual(list(batches_until([1, 2], 2, lambda: 20.0, 10.0)), [])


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
