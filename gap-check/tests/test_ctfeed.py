"""CT 新網域候選併入每日流程：讀 tools/ct-watch.mjs 的每日 CSV，篩掉舊網域與 165 已收錄的未知年齡網域。"""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from gapcheck.ctfeed import CT_DAILY_MAX, ct_domains, feed_status, merge

HEADER = "seen_utc,domain,host,score,reasons,issuer,log,registered\n"


def row(domain, registered=""):
    return f"2026-12-05T01:00:00.000Z,{domain},www.{domain},4.50,tld=top,Let's Encrypt,Argon,{registered}\n"


class TestFeedStatus(unittest.TestCase):
    NOW = datetime(2026, 12, 27, 1, 40, tzinfo=timezone.utc)  # 台北 12/27 09:40

    def status(self, files):
        with tempfile.TemporaryDirectory() as tmp:
            for day, text in files.items():
                Path(tmp, f"{day}.csv").write_text(HEADER + text, encoding="utf-8")
            return feed_status(Path(tmp), self.NOW)

    @staticmethod
    def seen(at):
        return f"{at},a.top,www.a.top,4.50,tld=top,LE,Argon,\n"

    def test_recent_candidate_is_ok(self):
        self.assertTrue(self.status({"2026-12-27": self.seen("2026-12-27T01:10:00.000Z")})[0])

    def test_yesterdays_file_counts_when_recent_enough(self):
        self.assertTrue(self.status({"2026-12-26": self.seen("2026-12-26T15:59:00.000Z")})[0])

    def test_feed_that_stopped_yesterday_is_reported_with_its_last_time(self):
        ok, msg = self.status({"2026-12-26": self.seen("2026-12-26T08:00:00.000Z")})
        self.assertFalse(ok)
        self.assertIn("2026-12-26 16:00", msg)

    def test_no_files_and_no_folder_are_reported(self):
        self.assertFalse(self.status({})[0])
        ok, msg = feed_status(Path("/nonexistent/ct"), self.NOW)
        self.assertFalse(ok)
        self.assertIn("掛載", msg)

    def test_half_written_last_line_is_ignored(self):
        self.assertTrue(self.status({"2026-12-27": self.seen("2026-12-27T01:10:00.000Z") + "2026-12-2"})[0])


class TestCtDomains(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, day, *rows):
        (self.dir / f"{day}.csv").write_text(HEADER + "".join(rows), encoding="utf-8")

    def test_keeps_young_domains_and_drops_old_ones(self):
        self.write("2026-12-05", row("young.top", "2026-12-01"), row("old.top", "2026-10-01"))
        self.assertEqual(ct_domains(self.dir, ["2026-12-05"], set(), "2026-12-06"), ["young.top"])

    def test_unknown_age_is_kept_unless_165_already_listed_it(self):
        self.write("2026-12-05", row("unknown.top"), row("listed.top"))
        self.assertEqual(ct_domains(self.dir, ["2026-12-05"], {"listed.top"}, "2026-12-06"), ["unknown.top"])

    def test_reads_several_days_in_order_without_duplicates(self):
        self.write("2026-12-05", row("a.top", "2026-12-04"), row("b.top", "2026-12-04"))
        self.write("2026-12-06", row("b.top", "2026-12-04"), row("c.top", "2026-12-06"))
        self.assertEqual(ct_domains(self.dir, ["2026-12-05", "2026-12-06"], set(), "2026-12-06"),
                         ["a.top", "b.top", "c.top"])

    def test_missing_directory_or_day_gives_nothing(self):
        self.assertEqual(ct_domains(self.dir / "absent", ["2026-12-05"], set(), "2026-12-06"), [])
        self.assertEqual(ct_domains(None, ["2026-12-05"], set(), "2026-12-06"), [])
        self.assertEqual(ct_domains(self.dir, ["2026-12-05"], set(), "2026-12-06"), [])

    def test_malformed_rows_are_skipped(self):
        self.write("2026-12-05", "garbage line\n", row("ok.top", "not-a-date"), row("good.top", "2026-12-05"),
                   row("", "2026-12-05"))
        self.assertEqual(ct_domains(self.dir, ["2026-12-05"], set(), "2026-12-06"), ["good.top"])

    def test_half_written_last_line_keeps_earlier_rows(self):
        path = self.dir / "2026-12-05.csv"
        path.write_bytes((HEADER + row("good.top", "2026-12-05")).encode() + "2026-12-05T01:00:00Z,台".encode()[:-1])
        self.assertEqual(ct_domains(self.dir, ["2026-12-05"], set(), "2026-12-06")[0], "good.top")

    def test_domains_are_lower_cased(self):
        self.write("2026-12-05", row("Mixed.TOP", "2026-12-05"))
        self.assertEqual(ct_domains(self.dir, ["2026-12-05"], set(), "2026-12-06"), ["mixed.top"])

    def test_daily_cap(self):
        self.write("2026-12-05", *(row(f"d{i}.top", "2026-12-05") for i in range(CT_DAILY_MAX + 5)))
        self.assertEqual(len(ct_domains(self.dir, ["2026-12-05"], set(), "2026-12-06")), CT_DAILY_MAX)


class TestMerge(unittest.TestCase):
    def test_adds_only_ct_domains_missing_from_the_nrd_list(self):
        merged, only_ct = merge(["a.top", "b.top"], ["b.top", "c.top"])
        self.assertEqual(merged, ["a.top", "b.top", "c.top"])
        self.assertEqual(only_ct, {"c.top"})


if __name__ == "__main__":
    unittest.main()
