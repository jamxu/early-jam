import unittest

from gapcheck.nrdeval import curve, recall_at_fpr, split_positives


class TestCurve(unittest.TestCase):
    def test_counts_at_each_threshold(self):
        pts = curve([3.0, 2.0, 1.0], [2.5, 0.5, 0.0, -1.0])
        self.assertEqual(pts[0], (3.0, 1 / 3, 0.0))
        self.assertEqual(pts[1], (2.5, 1 / 3, 0.25))
        self.assertEqual(pts[2], (2.0, 2 / 3, 0.25))

    def test_last_point_flags_everything(self):
        pts = curve([1.0], [0.0])
        self.assertEqual(pts[-1][1:], (1.0, 1.0))


class TestRecallAtFpr(unittest.TestCase):
    def test_best_recall_within_budget(self):
        pts = [(3.0, 0.2, 0.0), (2.0, 0.5, 0.001), (1.0, 0.9, 0.01)]
        self.assertEqual(recall_at_fpr(pts, 0.001), (2.0, 0.5, 0.001))

    def test_none_when_nothing_fits(self):
        self.assertIsNone(recall_at_fpr([(1.0, 0.9, 0.5)], 0.001))


class TestSplitPositives(unittest.TestCase):
    def test_dedups_base_and_keeps_first_month(self):
        rows = [("11412", "a.x.shop"), ("11509", "b.x.shop"), ("11509", "y.top")]
        train, test = split_positives(rows, "11508")
        self.assertEqual(train, ["x.shop"])
        self.assertEqual(test, ["y.top"])

    def test_skips_shared_hosting(self):
        train, test = split_positives([("11412", "a.workers.dev")], "11508")
        self.assertEqual((train, test), ([], []))


if __name__ == "__main__":
    unittest.main()
