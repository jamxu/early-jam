import tempfile
import unittest
from pathlib import Path

from gapcheck.tw165_recall import load_nrd, nrd_window, recall, registrable, render_recall_row

MODEL = {"tld=top": 5.0, "tld=com": 1.0}  # .top 過門檻、.com 不過
THRESHOLD = 4.2


def summary(**kw):
    base = {"month": "2026-11", "total": 9137, "flagged": 0, "candidates": 0,
            "nrd": 84, "nrd_over": 0, "over": 888, "nrd_days": 12, "nrd_from": "2026-11-19", "nrd_to": "2026-11-30"}
    return {**base, **kw}


class RegistrableTest(unittest.TestCase):
    def test_keeps_last_label_and_suffix(self):
        self.assertEqual(registrable("wshix.suues.top"), "suues.top")
        self.assertEqual(registrable("a.b.example.com.tw"), "example.com.tw")
        self.assertEqual(registrable("kevrahod.com"), "kevrahod.com")


class RecallTest(unittest.TestCase):
    def test_counts_165_domains_jam_flagged_or_listed_as_candidates(self):
        got = recall(["a.top", "b.com", "c.com"], flagged={"a.top"}, candidates={"b.com"}, nrd=None,
                     model=MODEL, threshold=THRESHOLD)
        self.assertEqual((got["total"], got["flagged"], got["candidates"]), (3, 1, 1))

    def test_matches_a_flagged_registrable_domain_for_a_165_subdomain(self):
        got = recall(["x.evil.top"], flagged={"evil.top"}, candidates=set(), nrd=None, model=MODEL, threshold=THRESHOLD)
        self.assertEqual(got["flagged"], 1)

    def test_a_flag_is_not_also_counted_as_a_candidate(self):
        got = recall(["a.top"], flagged={"a.top"}, candidates={"a.top"}, nrd=None, model=MODEL, threshold=THRESHOLD)
        self.assertEqual((got["flagged"], got["candidates"]), (1, 0))

    def test_counts_names_over_the_threshold_among_all_and_among_those_in_the_feed(self):
        got = recall(["a.top", "b.top", "c.com"], flagged=set(), candidates=set(), nrd={"a.top", "c.com"},
                     model=MODEL, threshold=THRESHOLD)
        self.assertEqual((got["over"], got["nrd"], got["nrd_over"]), (2, 2, 1))

    def test_without_feed_files_the_feed_counts_are_none(self):
        got = recall(["a.top"], flagged=set(), candidates=set(), nrd=None, model=MODEL, threshold=THRESHOLD)
        self.assertIsNone(got["nrd"])
        self.assertIsNone(got["nrd_over"])

    def test_ignores_case_and_duplicates(self):
        got = recall(["A.top", "a.top"], flagged={"a.TOP"}, candidates=set(), nrd=None, model=MODEL, threshold=THRESHOLD)
        self.assertEqual((got["total"], got["flagged"]), (1, 1))


class NrdFilesTest(unittest.TestCase):
    def test_window_runs_from_the_previous_month_to_the_end_of_the_165_month(self):
        self.assertEqual(nrd_window("2026-11"), ("2026-10-01", "2026-11-30"))
        self.assertEqual(nrd_window("2027-01"), ("2026-12-01", "2027-01-31"))

    def test_loads_only_files_inside_the_window(self):
        with tempfile.TemporaryDirectory() as d:
            for day, names in (("2026-09-30", "old.top"), ("2026-11-19", "a.top\nb.com"), ("2026-11-30", "c.top"),
                               ("2026-12-01", "late.top")):
                (Path(d) / f"{day}.txt").write_text(names + "\n", encoding="utf-8")
            names, days = load_nrd(Path(d), "2026-11")
        self.assertEqual(names, {"a.top", "b.com", "c.top"})
        self.assertEqual(days, ["2026-11-19", "2026-11-30"])

    def test_keeps_only_wanted_names_while_reading(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "2026-11-19.txt").write_text("A.top\nb.com\nc.top\n", encoding="utf-8")
            names, days = load_nrd(Path(d), "2026-11", wanted={"a.top", "c.top", "zz.top"})
        self.assertEqual((names, days), ({"a.top", "c.top"}, ["2026-11-19"]))

    def test_missing_directory_means_no_feed(self):
        self.assertEqual(load_nrd(Path("/nonexistent/nrd"), "2026-11"), (None, []))


class RenderTest(unittest.TestCase):
    def test_row_states_numerator_denominator_and_month(self):
        row = render_recall_row(summary())
        self.assertIn("Recall against 165's newly listed domains", row)
        self.assertIn("0 of 9,137 (November 2026)", row)
        self.assertIn("0 more were JamBrowser candidates", row)

    def test_row_states_feed_and_threshold_counts(self):
        row = render_recall_row(summary())
        self.assertIn("84 were in the new-domain feed JamBrowser scans (12 days available, 2026-11-19 to 2026-11-30)", row)
        self.assertIn("0 of them scored above the name threshold", row)
        self.assertIn("888 (9.7%) of all 9,137", row)

    def test_row_says_when_no_feed_files_were_kept(self):
        row = render_recall_row(summary(nrd=None, nrd_over=None, nrd_days=0, nrd_from=None, nrd_to=None))
        self.assertIn("no new-domain feed files were kept for that period", row)
        self.assertNotIn("days available", row)

    def test_row_is_a_table_row_for_the_auto_region(self):
        row = render_recall_row(summary())
        self.assertTrue(row.startswith("\n            <tr>"))
        self.assertTrue(row.endswith("</tr>\n            "))


if __name__ == "__main__":
    unittest.main()
