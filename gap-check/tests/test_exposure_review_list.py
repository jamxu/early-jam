import csv
import tempfile
import unittest
from pathlib import Path

from exposure_review_list import write_review_list

HEAD = "host,url,created_at,cofacts_scam,sampled_at,sb,dns,page_hit,jam_label\n"


class TestWriteReviewList(unittest.TestCase):
    def run_in(self, samples, old_review=None):
        d = Path(tempfile.mkdtemp())
        (d / "samples.csv").write_text(HEAD + samples, encoding="utf-8")
        if old_review:
            (d / "review-cofacts-20261206.csv").write_text(old_review, encoding="utf-8")
        return d, write_review_list(d / "samples.csv", d, "2026-12-14")

    def test_writes_dated_file_with_new_picks_only(self):
        d, out = self.run_in("a.top,https://a.top/,2026-12-10,,2026-12-11,MALWARE,live,,unlisted\n"
                             "b.top,https://b.top/,2026-12-10,true,2026-12-11,,live,,unlisted\n",
                             "host,review_verdict\na.top,correct\n")
        self.assertEqual(out, d / "review-exposure-20261214.csv")
        with out.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([(r["host"], r["review_reason"]) for r in rows], [("b.top", "cofacts")])

    def test_second_run_the_same_day_appends(self):
        d, first = self.run_in("b.top,https://b.top/,2026-12-10,true,2026-12-11,,live,,unlisted\n")
        with (d / "samples.csv").open("a", encoding="utf-8") as f:
            f.write("c.top,https://c.top/,2026-12-10,true,2026-12-11,,live,,unlisted\n")
        write_review_list(d / "samples.csv", d, "2026-12-14")
        with first.open(encoding="utf-8") as f:
            self.assertEqual([r["host"] for r in csv.DictReader(f)], ["b.top", "c.top"])

    def test_nothing_new_writes_no_file(self):
        d, out = self.run_in("a.top,https://a.top/,2026-12-10,,2026-12-11,MALWARE,live,,unlisted\n",
                             "host,review_verdict\na.top,correct\n")
        self.assertIsNone(out)
        self.assertFalse((d / "review-exposure-20261214.csv").exists())


if __name__ == "__main__":
    unittest.main()
