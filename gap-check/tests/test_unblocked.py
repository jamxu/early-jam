"""在線且未被擋的天數（純函式）。"""
import unittest

from gapcheck.unblocked import render_unblocked_row, unblocked_days

SINCE = "2026-11-27"


def label(domain, detected="2026-12-12", kind="shop_scam", public="false"):
    return {"domain": domain, "risk_type": kind, "detected_at": detected, "public_at_detection": public}


def risky(domain, detected="2026-12-12", verdict="risky", kind=""):
    return {"domain": domain, "detected_at": detected, "verdict": verdict, "risk_type": kind}


def event(domain, source, at):
    return {"domain": domain, "source": source, "public_at": at}


def checked(domain, first="2026-12-13", last="2026-12-20"):
    return {"domain": domain, "source": "checked", "at": first, "evidence": last}


def down(domain, first, last):
    return {"domain": domain, "source": "down", "at": first, "evidence": last}


def run(labels, events=(), rows=(), reviews=(), as_of="2026-12-20"):
    return unblocked_days(labels, list(events), list(rows), list(reviews), as_of=as_of, since=SINCE)


class UnblockedDaysTest(unittest.TestCase):
    def test_gambling_flag_retyped_into_a_scam_type_is_measured(self):
        got = run([label("a.shop", kind="gambling")], rows=[checked("a.shop")], reviews=[risky("a.shop", kind="fraud")])
        self.assertEqual(got["confirmed"], 1)

    def test_reviews_may_be_a_one_pass_iterator(self):
        got = unblocked_days([label("a.shop")], [], [checked("a.shop")], iter([risky("a.shop")]),
                             as_of="2026-12-20", since=SINCE)
        self.assertEqual((got["confirmed"], got["unreviewed"]), (1, 0))

    def test_flag_retyped_out_of_scam_types_is_not_measured(self):
        got = run([label("a.shop"), label("b.shop")], rows=[checked("a.shop"), checked("b.shop")],
                  reviews=[risky("a.shop", kind="illegal_goods"), risky("b.shop")])
        self.assertEqual((got["confirmed"], got["unreviewed"]), (1, 0))

    def test_window_ends_at_the_first_block(self):
        got = run([label("a.shop")], [event("a.shop", "isp", "2026-12-17"), event("a.shop", "safebrowsing", "2026-12-19")],
                  [checked("a.shop")], [risky("a.shop")])
        self.assertEqual((got["finished"], got["median"], got["total"]), (1, 5, 5))

    def test_window_ends_when_the_site_went_offline(self):
        got = run([label("a.shop")], rows=[checked("a.shop"), down("a.shop", "2026-12-15", "2026-12-17")],
                  reviews=[risky("a.shop")])
        self.assertEqual((got["finished"], got["median"]), (1, 3))

    def test_a_short_outage_does_not_end_the_window(self):
        got = run([label("a.shop")], rows=[checked("a.shop"), down("a.shop", "2026-12-19", "2026-12-20")],
                  reviews=[risky("a.shop")])
        self.assertEqual((got["finished"], got["open"], got["total"]), (0, 1, 8))

    def test_window_caps_at_60_days(self):
        got = run([label("a.shop")], rows=[checked("a.shop", last="2027-02-10")], reviews=[risky("a.shop")],
                  as_of="2027-03-01")
        self.assertEqual((got["finished"], got["median"]), (1, 60))

    def test_165_listing_is_not_a_block(self):
        got = run([label("a.shop")], [event("a.shop", "tw165", "2026-12-14")], [checked("a.shop")], [risky("a.shop")])
        self.assertEqual((got["finished"], got["open"]), (0, 1))

    def test_only_confirmed_risky_flags_count_and_unreviewed_are_listed(self):
        labels = [label("a.shop"), label("b.shop"), label("c.shop")]
        rows = [checked("a.shop"), checked("b.shop"), checked("c.shop")]
        got = run(labels, rows=rows, reviews=[risky("a.shop"), risky("b.shop", verdict="benign")])
        self.assertEqual((got["confirmed"], got["unreviewed"]), (1, 1))

    def test_flags_first_checked_late_are_not_measured(self):
        labels = [label("late.shop", "2026-12-01"), label("never.shop")]
        got = run(labels, rows=[checked("late.shop", first="2026-12-12")],
                  reviews=[risky("late.shop", "2026-12-01"), risky("never.shop")])
        self.assertEqual((got["confirmed"], got["unmeasured"]), (0, 2))

    def test_open_windows_stop_at_the_last_check(self):
        got = run([label("a.shop")], rows=[checked("a.shop", last="2026-12-15")], reviews=[risky("a.shop")])
        self.assertEqual((got["open"], got["total"]), (1, 3))

    def test_a_reflagged_domain_checked_before_its_flag_is_not_measured(self):
        labels = [label("a.shop", "2026-12-01"), label("a.shop", "2026-12-12")]
        rows = [checked("a.shop", first="2026-12-02"), down("a.shop", "2026-12-05", "2026-12-07")]
        got = run(labels, rows=rows, reviews=[risky("a.shop", "2026-12-01"), risky("a.shop")])
        self.assertEqual((got["confirmed"], got["unmeasured"], got["median"]), (1, 1, 4))

    def test_gambling_and_public_flags_are_left_out(self):
        labels = [label("bet.top", kind="gambling"), label("pub.shop", public="true")]
        got = run(labels, rows=[checked("bet.top"), checked("pub.shop")], reviews=[risky("bet.top"), risky("pub.shop")])
        self.assertEqual((got["confirmed"], got["unmeasured"], got["unreviewed"]), (0, 0, 0))


class RenderTest(unittest.TestCase):
    def test_collecting_row_says_it_is_not_part_of_phase_0(self):
        html = render_unblocked_row({"confirmed": 2, "finished": 1, "open": 1, "median": 3, "total": 9,
                                     "unreviewed": 4, "unmeasured": 5})
        self.assertIn("not part of the Phase 0 decision", html)
        self.assertIn("Collecting", html)
        self.assertIn("median 3 days over 1 finished", html)
        self.assertIn("4 waiting for review", html)

    def test_no_finished_flag_yet(self):
        html = render_unblocked_row({"confirmed": 0, "finished": 0, "open": 0, "median": None, "total": 0,
                                     "unreviewed": 0, "unmeasured": 0})
        self.assertIn("no confirmed flag has finished", html)


if __name__ == "__main__":
    unittest.main()
