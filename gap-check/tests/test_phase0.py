import unittest

from gapcheck.phase0 import DEADLINE, days_left, forecast_line, is_behind, phase0_counts


def label(domain, kind="fraud", detected="2026-11-28"):
    return {"domain": domain, "risk_type": kind, "detected_at": detected, "public_at_detection": "false"}


def review(domain, detected="2026-11-28", verdict="risky"):
    return {"domain": domain, "detected_at": detected, "verdict": verdict}


SINCE = "2026-11-27"


class Phase0CountsTest(unittest.TestCase):
    def test_counts_confirmed_young_mature_and_waiting(self):
        labels = [label("a.top"), label("b.top", detected="2026-12-10"), label("c.top")]
        got = phase0_counts(labels, [], [review("a.top"), review("b.top", "2026-12-10")],
                            as_of="2026-12-28", since=SINCE)
        self.assertEqual((got["d30"], got["young"], got["unreviewed"]), (1, 1, 1))

    def test_gambling_and_adult_are_not_waiting_for_review(self):
        labels = [label("g.top", kind="gambling"), label("x.top", kind="adult")]
        got = phase0_counts(labels, [], [], as_of="2026-12-13", since=SINCE)
        self.assertEqual(got["unreviewed"], 0)

    def test_flags_after_the_deadline_are_not_counted(self):
        labels = [label("late.top", detected="2027-01-02")]
        got = phase0_counts(labels, [], [review("late.top", "2027-01-02")], as_of="2027-01-05", since=SINCE)
        self.assertEqual((got["young"], got["unreviewed"]), (0, 0))

    def test_flag_on_the_deadline_still_counts(self):
        got = phase0_counts([label("d.top", detected=DEADLINE)], [], [], as_of=DEADLINE, since=SINCE)
        self.assertEqual(got["unreviewed"], 1)


class PaceTest(unittest.TestCase):
    def test_days_left_to_deadline(self):
        self.assertEqual(days_left("2026-12-13"), 18)
        self.assertEqual(days_left(DEADLINE), 0)
        self.assertEqual(days_left("2027-01-02"), -2)

    def test_behind_when_more_than_five_a_day_are_needed(self):
        self.assertFalse(is_behind(90, 18))
        self.assertTrue(is_behind(91, 18))

    def test_any_waiting_on_the_last_day_is_behind(self):
        self.assertTrue(is_behind(1, 0))
        self.assertFalse(is_behind(0, 0))

    def test_never_behind_after_the_deadline(self):
        self.assertFalse(is_behind(50, -1))


class LineTest(unittest.TestCase):
    GAP = {"d30": 2, "young": 59, "unreviewed": 36}

    def test_ok_line_lists_the_four_numbers(self):
        line = forecast_line(self.GAP, 18)
        self.assertTrue(line.startswith("OK   phase0: "))
        for part in ("59 confirmed under 30 days", "2 still unblocked at 30 days",
                     "36 waiting for review", "18 days to 2026-12-31"):
            self.assertIn(part, line)

    def test_warn_line_when_behind(self):
        line = forecast_line({**self.GAP, "unreviewed": 91}, 18)
        self.assertTrue(line.startswith("WARN phase0: "))
        self.assertIn("review over 5 a day to finish", line)

    def test_after_the_deadline_only_reports_numbers(self):
        line = forecast_line(self.GAP, -3)
        self.assertTrue(line.startswith("OK   phase0: "))
        self.assertIn("deadline 2026-12-31 passed", line)


class RunTest(unittest.TestCase):
    def write(self, path, header, rows):
        path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")

    def test_reads_labels_events_and_human_reviews_from_a_directory(self):
        import tempfile
        from pathlib import Path
        from phase0_forecast import run

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            self.write(d / "labels.csv", "domain,risk_type,detected_at,public_at_detection",
                       ["a.top,fraud,2026-12-01,false", "b.top,shop_scam,2026-12-02,false",
                        "c.top,gambling,2026-12-02,false"])
            self.write(d / "public_events.csv", "domain,source,public_at", [])
            self.write(d / "review-x.csv", "domain,detected_at,reviewed_by,reviewed_at,review_verdict,review_risk_type",
                       ["a.top,2026-12-01,tester,,risky,", "b.top,2026-12-02,,,risky,"])
            line = run(d, "2026-12-13")
        self.assertIn("1 confirmed under 30 days", line)
        self.assertIn("1 waiting for review", line)  # b.top 沒有審核者，不算人工確認

    def test_missing_or_empty_data_fails_instead_of_reporting_zero(self):
        import tempfile
        from pathlib import Path
        from phase0_forecast import run

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            with self.assertRaises(OSError):
                run(d, "2026-12-13")
            self.write(d / "labels.csv", "domain,risk_type,detected_at,public_at_detection", [])
            self.write(d / "public_events.csv", "domain,source,public_at", [])
            with self.assertRaises(ValueError):
                run(d, "2026-12-13")


if __name__ == "__main__":
    unittest.main()
