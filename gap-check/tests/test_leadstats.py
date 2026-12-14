"""/progress 第 04 節：領先時間與 Safe Browsing 前標記比例的計算。"""
import unittest

from gapcheck.leadstats import lead_summary, sb_share


def label(domain, detected, public="false", evidence=""):
    return {"domain": domain, "detected_at": detected, "public_at_detection": public, "evidence": evidence}


def event(domain, source, public_at):
    return {"domain": domain, "source": source, "public_at": public_at, "evidence": ""}


def listed(domain, date, source):
    return {"domain": domain, "listed": date, "source": source}


LABELS = [label("a.top", "2026-11-24"), label("b.top", "2026-11-24"), label("c.top", "2026-11-25"),
          label("d.top", "2026-11-25"), label("p.top", "2026-11-24", "true", "sb=SOCIAL_ENGINEERING; dns=live"),
          label("q.top", "2026-11-24", "true", "sb=none; dns=isp_blocked")]


class TestLeadSummary(unittest.TestCase):
    def test_takes_earliest_of_isp_safe_browsing_and_lists(self):
        events = [event("a.top", "safebrowsing", "2026-11-30"), event("a.top", "isp", "2026-11-27")]
        s = lead_summary(LABELS, events, [listed("a.top", "2026-11-28", "tw165"), listed("b.top", "2026-11-26", "cert-pl")])
        self.assertEqual(s["n"], 2)
        self.assertEqual(s["median"], 2.5)
        self.assertEqual(s["by_source"], {"isp": 1, "cert-pl": 1})

    def test_ignores_flags_already_public_and_unknown_domains(self):
        s = lead_summary(LABELS, [event("zz.top", "isp", "2026-11-27")], [listed("p.top", "2026-11-28", "tw165")])
        self.assertEqual((s["n"], s["median"]), (0, None))

    def test_uses_earliest_detection_when_flagged_twice(self):
        labels = LABELS + [label("a.top", "2026-11-27")]
        s = lead_summary(labels, [], [listed("a.top", "2026-11-28", "tw165")])
        self.assertEqual(s["median"], 4)


class TestSbShare(unittest.TestCase):
    def test_counts_later_safe_browsing_marks_against_all_safe_browsing_marks(self):
        events = [event("a.top", "safebrowsing", "2026-11-30"), event("b.top", "isp", "2026-11-27")]
        self.assertEqual(sb_share(LABELS, events), (1, 2))

    def test_no_safe_browsing_marks(self):
        self.assertEqual(sb_share([label("a.top", "2026-11-24")], []), (0, 0))


if __name__ == "__main__":
    unittest.main()
