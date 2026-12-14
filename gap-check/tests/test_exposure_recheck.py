"""曝光點取樣第 2 步：每天重查到網站下線（純函式）。"""
import unittest

from gapcheck import exposure_recheck as er

FLAGGED = {"host": "flagged.top", "url": "https://flagged.top/", "sampled_at": "2026-12-08", "sb": "MALWARE",
           "dns": "isp_blocked"}
QUIET = {"host": "quiet.shop", "url": "https://quiet.shop/pay", "sampled_at": "2026-12-08", "sb": "", "dns": "live"}
OLD = {"host": "old.top", "url": "http://old.top/", "sampled_at": "2026-10-01", "sb": "", "dns": "live"}
TODAY_SAMPLE = {"host": "new.top", "url": "http://new.top/", "sampled_at": "2026-12-11", "sb": "", "dns": "live"}


def ev(host, source, at, evidence=""):
    return {"host": host, "source": source, "at": at, "evidence": evidence}


class DueTest(unittest.TestCase):
    def test_rechecked_from_the_day_after_sampling_for_60_days(self):
        got = er.due([FLAGGED, QUIET, OLD, TODAY_SAMPLE], "2026-12-11")
        self.assertEqual([s["host"] for s in got], ["flagged.top", "quiet.shop"])
        self.assertEqual([s["host"] for s in er.due([QUIET], "2027-02-06")], ["quiet.shop"])  # 60 天
        self.assertEqual(er.due([QUIET], "2027-02-07"), [])


class MissingTest(unittest.TestCase):
    def test_sources_already_warning_when_sampled_are_not_rechecked(self):
        self.assertEqual(er.missing(FLAGGED, {}), set())
        self.assertEqual(er.missing(QUIET, {}), {"safebrowsing", "isp"})

    def test_sources_with_an_event_are_not_rechecked(self):
        idx = er.index([ev("quiet.shop", "isp", "2026-12-10", "isp_blocked")])
        self.assertEqual(er.missing(QUIET, idx), {"safebrowsing"})


class OfflineTest(unittest.TestCase):
    def test_offline_after_three_consecutive_down_days(self):
        self.assertFalse(er.is_offline(None))
        self.assertFalse(er.is_offline(ev("a", "down", "2026-12-09", "2026-12-10")))
        self.assertTrue(er.is_offline(ev("a", "down", "2026-12-09", "2026-12-11")))


class UpdateTest(unittest.TestCase):
    def run_update(self, events, threats=None, isp=(), alive=None, today="2026-12-11"):
        alive = {"flagged.top": True, "quiet.shop": True} if alive is None else alive
        return er.update(events, [FLAGGED, QUIET], threats or {}, set(isp), alive, today)

    def test_first_safe_browsing_and_isp_warning_is_recorded_once(self):
        rows = self.run_update([], {"quiet.shop": {"SOCIAL_ENGINEERING"}}, {"quiet.shop"})
        self.assertEqual(rows, [ev("quiet.shop", "safebrowsing", "2026-12-11", "SOCIAL_ENGINEERING"),
                                ev("quiet.shop", "isp", "2026-12-11", "isp_blocked")])
        again = self.run_update(rows, {"quiet.shop": {"MALWARE"}}, {"quiet.shop"}, today="2026-12-12")
        self.assertEqual(again, rows)

    def test_a_down_streak_keeps_its_first_day(self):
        day1 = self.run_update([], alive={"flagged.top": True, "quiet.shop": False})
        self.assertEqual(day1, [ev("quiet.shop", "down", "2026-12-11", "2026-12-11")])
        day2 = self.run_update(day1, alive={"flagged.top": True, "quiet.shop": False}, today="2026-12-12")
        self.assertEqual(day2, [ev("quiet.shop", "down", "2026-12-11", "2026-12-12")])

    def test_a_missed_day_restarts_the_streak(self):
        down = [ev("quiet.shop", "down", "2026-12-08", "2026-12-09")]  # 12/10 沒查
        rows = self.run_update(down, alive={"flagged.top": True, "quiet.shop": False})
        self.assertEqual(rows, [ev("quiet.shop", "down", "2026-12-11", "2026-12-11")])

    def test_back_online_clears_the_streak(self):
        down = [ev("quiet.shop", "down", "2026-12-08", "2026-12-10")]
        self.assertEqual(self.run_update(down), [])

    def test_rows_of_other_hosts_and_sources_are_kept(self):
        keep = [ev("gone.top", "down", "2026-11-01", "2026-11-03"), ev("quiet.shop", "jam", "2026-12-10")]
        self.assertEqual(self.run_update(keep), keep)


class PlanTest(unittest.TestCase):
    def test_offline_sites_only_get_the_liveness_check(self):
        events = [ev("quiet.shop", "down", "2026-12-08", "2026-12-10")]
        sb, dns, alive = er.plan(er.due([FLAGGED, QUIET], "2026-12-11"), er.index(events))
        self.assertEqual((sb, dns), ([], []))
        self.assertEqual([s["host"] for s in alive], ["flagged.top", "quiet.shop"])

    def test_online_sites_get_the_sources_they_still_miss(self):
        sb, dns, _ = er.plan(er.due([FLAGGED, QUIET], "2026-12-11"), {})
        self.assertEqual(([s["host"] for s in sb], [s["host"] for s in dns]), (["quiet.shop"], ["quiet.shop"]))


class SummaryTest(unittest.TestCase):
    def test_summary_counts_new_warnings_and_offline_sites(self):
        new = [ev("a", "safebrowsing", "2026-12-11"), ev("b", "down", "2026-12-09", "2026-12-11"),
               ev("c", "down", "2026-12-11", "2026-12-11")]
        self.assertEqual(er.summary(5, [], new), "曝光點重查 5 筆：新警告 Safe Browsing 1、ISP 0；已下線 1 筆")


if __name__ == "__main__":
    unittest.main()
