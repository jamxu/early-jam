import csv
import tempfile
import unittest
from pathlib import Path

from review_batch import BATCH_FIELDS, make_batch, next_batch_number


def write(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read(path):
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


LABEL_FIELDS = ["domain", "risk_type", "source", "evidence", "detected_at"]


def label(domain, risk_type, detected_at="2026-12-20"):
    return {"domain": domain, "risk_type": risk_type, "source": "page", "evidence": "page=cod|line", "detected_at": detected_at}


class TestReviewBatch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.labels = self.dir / "labels.csv"

    def tearDown(self):
        self.tmp.cleanup()

    def batch(self, labels, date="2026-12-26"):
        write(self.labels, labels, LABEL_FIELDS)
        return make_batch(self.labels, self.dir, date)

    def test_scam_flags_all_go_in_and_gambling_is_sampled(self):
        labels = [label(f"f{i}.top", "fraud") for i in range(12)] + [label(f"g{i}.top", "gambling") for i in range(60)]
        out = self.batch(labels)
        rows = read(out["batch"])
        self.assertEqual(list(rows[0]), BATCH_FIELDS)
        self.assertEqual(sum(r["risk_type"] == "fraud" for r in rows), 12)
        self.assertEqual(sum(r["risk_type"] == "gambling" for r in rows), 6)
        drawn = read(out["sampling"])
        self.assertEqual(len(drawn), 60)
        self.assertEqual(sum(r["picked"] == "yes" for r in drawn), 6)

    def test_sampled_rows_are_marked_in_the_note(self):
        rows = read(self.batch([label("g.top", "gambling"), label("f.top", "fraud")])["batch"])
        notes = {r["domain"]: r["review_note"] for r in rows}
        self.assertTrue(notes["g.top"].startswith("抽樣；"))
        self.assertTrue(notes["f.top"].startswith("來源=page"))

    def test_reviewed_pending_and_already_drawn_flags_are_left_out(self):
        fields = BATCH_FIELDS
        write(self.dir / "review-batch3-20261203.csv",
              [{**label("done.top", "fraud"), "reviewed_by": "jamxu", "review_verdict": "risky"}], fields)
        write(self.dir / "pending-review-batch4-20261210.csv", [label("waiting.top", "fraud")], fields)
        write(self.dir / "sampling-20261220.csv",
              [{"domain": "old.top", "detected_at": "2026-12-20", "risk_type": "gambling", "picked": "no"}],
              ["domain", "detected_at", "risk_type", "picked"])
        out = self.batch([label(d, t) for d, t in (("done.top", "fraud"), ("waiting.top", "fraud"),
                                                    ("old.top", "gambling"), ("new.top", "fraud"))])
        self.assertEqual([r["domain"] for r in read(out["batch"])], ["new.top"])
        self.assertEqual(out["batch"].name, "pending-review-batch5-20261226.csv")

    def test_an_unreviewed_row_in_a_review_file_is_still_waiting(self):
        write(self.dir / "review-batch3-20261203.csv", [label("open.top", "fraud")], BATCH_FIELDS)
        out = self.batch([label("open.top", "fraud"), label("new.top", "fraud")])
        self.assertEqual([r["domain"] for r in read(out["batch"])], ["new.top"])

    def test_refuses_to_overwrite_and_writes_nothing_when_empty(self):
        self.batch([label("f.top", "fraud")])
        with self.assertRaises(FileExistsError):
            make_batch(self.labels, self.dir, "2026-12-26", number=1)
        self.assertIsNone(make_batch(self.labels, self.dir, "2026-12-27"))

    def test_rows_missing_domain_date_or_type_stop_the_batch_before_writing(self):
        with self.assertRaises(ValueError):
            self.batch([label("f.top", "fraud"), label("g.top", "")])
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["labels.csv"])

    def test_next_batch_number(self):
        names = ["review-batch9-20261220.csv", "pending-review-batch4-20261210.csv", "review-site-evidence-20261129.csv"]
        self.assertEqual(next_batch_number(names), 10)
        self.assertEqual(next_batch_number([]), 1)


if __name__ == "__main__":
    unittest.main()
