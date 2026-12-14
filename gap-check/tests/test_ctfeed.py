"""CT 新網域候選併入每日流程：讀 tools/ct-watch.mjs 的每日 CSV，篩掉舊網域與 165 已收錄的未知年齡網域。"""
import tempfile
import unittest
from pathlib import Path

from gapcheck.ctfeed import CT_DAILY_MAX, ct_domains, merge

HEADER = "seen_utc,domain,host,score,reasons,issuer,log,registered\n"


def row(domain, registered=""):
    return f"2026-12-05T01:00:00.000Z,{domain},www.{domain},4.50,tld=top,Let's Encrypt,Argon,{registered}\n"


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
