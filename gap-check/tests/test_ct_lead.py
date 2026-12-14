import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from gapcheck.ct_lead import (covered_from, ct_first_seen, ct_lead, lead_summary, nrd_first_day, nrd_ready,
                              render_ct_lead_row)


def utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def label(domain, risk="fraud", day="2026-12-09"):
    return {"domain": domain, "risk_type": risk, "detected_at": day}


def write_ct(d, day, rows):
    lines = ["seen_utc,domain,host,score,reasons,issuer,log,registered"]
    lines += [f"{seen},{dom},www.{dom},5,len<=6,CA,log," for seen, dom in rows]
    (d / f"{day}.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


class NrdReadyTest(unittest.TestCase):
    def test_a_feed_day_is_scored_at_the_next_morning_run_0930_taipei(self):
        self.assertEqual(nrd_ready("2026-12-08"), utc("2026-12-09T01:30:00"))


class FirstSeenTest(unittest.TestCase):
    def test_ct_keeps_the_earliest_sighting_of_wanted_domains_only(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            write_ct(d, "2026-12-08", [("2026-12-08T05:00:00.000Z", "a.top"), ("2026-12-08T06:00:00.000Z", "x.top")])
            write_ct(d, "2026-12-07", [("2026-12-07T23:00:00.000Z", "A.top")])
            got = ct_first_seen(d, {"a.top"})
        self.assertEqual(got, {"a.top": utc("2026-12-07T23:00:00")})

    def test_ct_skips_rows_without_a_readable_time_and_a_missing_dir_is_empty(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            write_ct(d, "2026-12-08", [("", "a.top"), ("2026-12-08T0", "a.top")])
            self.assertEqual(ct_first_seen(d, {"a.top"}), {})
            self.assertEqual(ct_first_seen(d / "none", {"a.top"}), {})

    def test_nrd_keeps_the_first_feed_day_listing_the_domain(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "2026-12-09.txt").write_text("a.top\nB.TOP\n")
            (d / "2026-12-08.txt").write_text("a.top\n")
            (d / "summary.txt").write_text("a.top\n")
            got = nrd_first_day(d, {"a.top", "b.top", "c.top"})
        self.assertEqual(got, {"a.top": "2026-12-08", "b.top": "2026-12-09"})


class CoveredFromTest(unittest.TestCase):
    def test_starts_at_the_latest_unbroken_run_of_feed_days(self):
        days = ["2026-11-29", "2026-11-30", "2026-12-07", "2026-12-08", "2026-12-09"]
        self.assertEqual(covered_from(days), "2026-12-07")
        self.assertIsNone(covered_from([]))


class LeadSummaryTest(unittest.TestCase):
    CT = {"a.top": utc("2026-12-07T01:30:00"), "b.top": utc("2026-12-08T13:30:00"),
          "c.top": utc("2026-12-09T01:30:00"), "d.top": utc("2026-12-09T00:00:00")}
    NRD = {"a.top": "2026-12-08", "b.top": "2026-12-08", "c.top": "2026-12-07", "e.top": "2026-12-08"}

    def test_lead_is_feed_scoring_time_minus_first_ct_sighting_in_hours(self):
        got = lead_summary(["a.top", "b.top", "c.top", "d.top", "e.top"], self.CT, self.NRD, "2026-12-01", "2026-12-09")
        # a：48 小時，b：12 小時，c：CT 晚 24 小時
        self.assertEqual((got["total"], got["both"], got["earlier"]), (5, 3, 2))
        self.assertEqual((got["median_h"], got["min_h"], got["max_h"]), (12, -24, 48))
        self.assertEqual((got["only_ct"], got["only_nrd"], got["unmeasured"]), (1, 1, 0))

    def test_ct_only_counts_need_feed_files_from_3_days_before_to_the_sighting(self):
        # d 在 12/09 首次出現：清單要從 12/06 起連續且到 12/09 才算「只有 CT」
        self.assertEqual(lead_summary(["d.top"], self.CT, self.NRD, "2026-12-07", "2026-12-09")["unmeasured"], 1)
        self.assertEqual(lead_summary(["d.top"], self.CT, self.NRD, "2026-12-06", "2026-12-08")["unmeasured"], 1)
        got = lead_summary(["d.top"], self.CT, self.NRD, "2026-12-06", "2026-12-09")
        self.assertEqual((got["only_ct"], got["unmeasured"]), (1, 0))

    def test_no_overlap_has_no_median(self):
        got = lead_summary(["d.top"], self.CT, self.NRD, "2026-12-01", "2026-12-09")
        self.assertEqual((got["both"], got["median_h"], got["only_ct"]), (0, None, 1))


class CtLeadTest(unittest.TestCase):
    def test_counts_flags_since_ct_joined_and_splits_scam_types(self):
        with tempfile.TemporaryDirectory() as t:
            ct, nrd = Path(t, "ct"), Path(t, "nrd")
            ct.mkdir(), nrd.mkdir()
            write_ct(ct, "2026-12-07", [("2026-12-07T01:30:00.000Z", "a.top"), ("2026-12-07T01:30:00.000Z", "g.top")])
            for day in ("2026-12-04", "2026-12-05", "2026-12-06", "2026-12-07"):
                (nrd / f"{day}.txt").write_text("")
            (nrd / "2026-12-08.txt").write_text("a.top\ng.top\n")
            labels = [label("a.top"), label("a.top", day="2026-12-10"), label("g.top", "gambling"),
                      label("old.top", day="2026-12-01")]
            got = ct_lead(labels, ct, nrd)
        self.assertEqual((got["all"]["total"], got["scam"]["total"]), (2, 1))
        self.assertEqual((got["all"]["median_h"], got["since"], got["nrd_to"]), (48, "2026-12-08", "2026-12-08"))

    def test_missing_dirs_give_none(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertIsNone(ct_lead([label("a.top")], Path(t, "ct"), Path(t, "nrd")))


class RenderTest(unittest.TestCase):
    def s(self, **kw):
        base = {"total": 200, "both": 10, "earlier": 8, "median_h": 30, "min_h": -5, "max_h": 70,
                "only_ct": 150, "only_nrd": 20, "unmeasured": 0}
        return {**base, **kw}

    def test_row_states_median_lead_overlap_and_ct_only_counts(self):
        row = render_ct_lead_row({"all": self.s(), "scam": self.s(total=30, both=2, median_h=40, only_ct=25),
                                  "since": "2026-12-08", "nrd_from": "2026-12-07", "nrd_to": "2026-12-09"})
        self.assertIn("<td>Tracked</td>", row)
        self.assertIn("median 30 hours earlier (n = 10; 8 of 10 earlier; range -5 to 70 hours)", row)
        self.assertIn("150 were found only by CT", row)
        self.assertIn("Phishing, fraud, scam shops and false ads: 30 flags; median 40 hours earlier (n = 2", row)
        self.assertIn("since 2026-12-08", row)
        self.assertNotIn("could not be measured", row)

    def test_row_says_how_many_could_not_be_measured(self):
        row = render_ct_lead_row({"all": self.s(unmeasured=12), "scam": self.s(), "since": "2026-12-08",
                                  "nrd_from": "2026-12-07", "nrd_to": "2026-12-09"})
        self.assertIn("12 first seen by CT outside the feed files kept (2026-12-07 to 2026-12-09) could not be measured", row)

    def test_a_negative_median_reads_as_later(self):
        row = render_ct_lead_row({"all": self.s(median_h=-12, earlier=3), "scam": self.s(), "since": "2026-12-08",
                                  "nrd_from": "2026-12-07", "nrd_to": "2026-12-09"})
        self.assertIn("median 12 hours later (n = 10; 3 of 10 earlier;", row)

    def test_row_without_overlap_says_so(self):
        row = render_ct_lead_row({"all": self.s(both=0, earlier=0, median_h=None), "scam": self.s(total=0, both=0, median_h=None),
                                  "since": "2026-12-08", "nrd_from": "2026-12-07", "nrd_to": "2026-12-09"})
        self.assertIn("no flag was in both yet", row)
        self.assertIn("Collecting</span>", row)


if __name__ == "__main__":
    unittest.main()
