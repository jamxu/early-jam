import unittest

from gapcheck.report import Row, format_summary, summarize


def row(dns, sb):
    return Row("x.cc", "2026-10", "金融保險", dns, sb, "", "")


class TestSummarize(unittest.TestCase):
    def test_gap_is_reachable_on_isp_dns_and_unflagged(self):
        rows = [row("live", False), row("live", True), row("isp_blocked", False), row("dead", False)]
        s = summarize(rows)
        self.assertEqual(s["total"], 4)
        self.assertEqual(s["sb_flagged"], 1)
        self.assertEqual(s["dns"]["isp_blocked"], 1)
        self.assertEqual(s["reachable_public"], 3)
        self.assertEqual(s["reachable_isp"], 2)
        self.assertEqual(s["gap"], 1)

    def test_errors_are_not_counted_as_reachable(self):
        s = summarize([row("error", False), row("live", False)])
        self.assertEqual(s["reachable_public"], 1)
        self.assertEqual(s["dns"]["error"], 1)

    def test_unknown_sb_is_not_counted(self):
        s = summarize([row("live", None)])
        self.assertIsNone(s["sb_flagged"])
        self.assertIsNone(s["gap"])

    def test_format_mentions_percentages(self):
        text = format_summary(summarize([row("live", False), row("isp_blocked", True)]))
        self.assertIn("50.0%", text)


if __name__ == "__main__":
    unittest.main()
