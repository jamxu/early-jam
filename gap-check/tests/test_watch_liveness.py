"""標記在線檢查（純函式）與共用的下線判斷。"""
import unittest

from gapcheck import liveness
from gapcheck import watch_liveness as wl


def flag(domain, detected_at="2026-12-10", risk_type="shop_scam", public="false"):
    return {"domain": domain, "detected_at": detected_at, "risk_type": risk_type, "public_at_detection": public}


def row(domain, source, at, evidence):
    return {"domain": domain, "source": source, "at": at, "evidence": evidence}


class StreakTest(unittest.TestCase):
    def test_a_down_streak_continues_only_from_yesterday(self):
        self.assertEqual(liveness.streak_start("2026-12-09", "2026-12-10", "2026-12-11"), "2026-12-09")
        self.assertEqual(liveness.streak_start("2026-12-08", "2026-12-09", "2026-12-11"), "2026-12-11")
        self.assertEqual(liveness.streak_start("", "", "2026-12-11"), "2026-12-11")

    def test_offline_after_three_consecutive_days(self):
        self.assertFalse(liveness.is_offline("2026-12-09", "2026-12-10"))
        self.assertTrue(liveness.is_offline("2026-12-09", "2026-12-11"))


class DueTest(unittest.TestCase):
    TODAY = "2026-12-11"

    def test_unpublished_scam_flags_from_day_1_to_day_60(self):
        labels = [flag("a.shop"), flag("today.shop", "2026-12-11"), flag("old.shop", "2026-10-11"),
                  flag("day60.shop", "2026-10-12")]
        self.assertEqual(wl.due(labels, [], [], self.TODAY), ["a.shop", "day60.shop"])

    def test_gambling_adult_and_public_flags_are_skipped(self):
        labels = [flag("bet.top", risk_type="gambling"), flag("x.top", risk_type="adult"), flag("pub.shop", public="true")]
        self.assertEqual(wl.due(labels, [], [], self.TODAY), [])

    def test_blocked_or_offline_sites_are_no_longer_checked(self):
        labels = [flag("sb.shop"), flag("isp.shop"), flag("165.shop"), flag("gone.shop"), flag("flaky.shop")]
        events = [{"domain": "sb.shop", "source": "safebrowsing", "public_at": "2026-12-11"},
                  {"domain": "isp.shop", "source": "isp", "public_at": "2026-12-11"},
                  {"domain": "165.shop", "source": "tw165", "public_at": "2026-12-11"}]
        rows = [row("gone.shop", "down", "2026-12-08", "2026-12-10"), row("flaky.shop", "down", "2026-12-09", "2026-12-10")]
        self.assertEqual(wl.due(labels, events, rows, self.TODAY), ["165.shop", "flaky.shop"])


class BlockedFirstTest(unittest.TestCase):
    def test_flags_blocked_before_their_first_check_still_get_a_checked_day(self):
        labels = [flag("sb.shop"), flag("seen.shop"), flag("bet.top", risk_type="gambling")]
        events = [{"domain": d, "source": "isp", "public_at": "2026-12-11"} for d in ("sb.shop", "seen.shop", "bet.top")]
        rows = [row("seen.shop", "checked", "2026-12-11", "2026-12-11")]
        self.assertEqual(wl.unchecked_blocked(labels, events, rows, "2026-12-11"), ["sb.shop"])
        self.assertEqual(wl.mark_checked(rows, ["sb.shop"], "2026-12-11"),
                         rows + [row("sb.shop", "checked", "2026-12-11", "2026-12-11")])


class OutageTest(unittest.TestCase):
    def test_every_site_down_in_one_run_looks_like_our_network(self):
        self.assertTrue(wl.looks_like_outage({f"{i}.shop": False for i in range(5)}))
        self.assertFalse(wl.looks_like_outage({**{f"{i}.shop": False for i in range(5)}, "up.shop": True}))
        self.assertFalse(wl.looks_like_outage({"a.shop": False, "b.shop": False}))


class UpdateTest(unittest.TestCase):
    def test_first_check_records_the_day_and_a_down_streak(self):
        got = wl.update([], {"a.shop": True, "b.shop": False}, "2026-12-11")
        self.assertEqual(got, [row("a.shop", "checked", "2026-12-11", "2026-12-11"),
                               row("b.shop", "checked", "2026-12-11", "2026-12-11"),
                               row("b.shop", "down", "2026-12-11", "2026-12-11")])

    def test_checked_keeps_its_first_day_and_streaks_continue(self):
        old = [row("b.shop", "checked", "2026-12-08", "2026-12-10"), row("b.shop", "down", "2026-12-09", "2026-12-10")]
        got = wl.update(old, {"b.shop": False}, "2026-12-11")
        self.assertEqual(got, [row("b.shop", "checked", "2026-12-08", "2026-12-11"),
                               row("b.shop", "down", "2026-12-09", "2026-12-11")])

    def test_a_reachable_site_drops_its_streak_and_unchecked_rows_stay(self):
        old = [row("b.shop", "checked", "2026-12-08", "2026-12-10"), row("b.shop", "down", "2026-12-10", "2026-12-10"),
               row("gone.shop", "down", "2026-12-01", "2026-12-03")]
        got = wl.update(old, {"b.shop": True}, "2026-12-11")
        self.assertEqual(got, [row("gone.shop", "down", "2026-12-01", "2026-12-03"),
                               row("b.shop", "checked", "2026-12-08", "2026-12-11")])

    def test_summary_counts_checks_down_and_offline(self):
        rows = [row("a", "down", "2026-12-11", "2026-12-11"), row("b", "down", "2026-12-09", "2026-12-11")]
        self.assertEqual(wl.summary(5, rows), "標記在線檢查 5 筆：連不上 2 筆，其中已下線 1 筆")


if __name__ == "__main__":
    unittest.main()
