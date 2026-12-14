import unittest

from gapcheck.recheck import EVENT_FIELDS, leads, new_events, pending, weekly


def lab(domain, detected="2026-11-23", public="false"):
    return {"domain": domain, "detected_at": detected, "public_at_detection": public}


def ev(domain, source, at="2026-11-30"):
    return {"domain": domain, "source": source, "public_at": at, "evidence": ""}


class TestPending(unittest.TestCase):
    def test_only_private_recent_and_not_today(self):
        labels = [lab("a.top"), lab("pub.top", public="true"), lab("old.top", detected="2026-09-01"),
                  lab("new.top", detected="2026-11-25")]
        self.assertEqual(pending(labels, [], "2026-11-25", max_age=60), {"a.top": {"isp", "safebrowsing"}})

    def test_sources_already_seen_are_skipped(self):
        labels = [lab("a.top"), lab("b.top")]
        events = [ev("a.top", "isp"), ev("b.top", "isp"), ev("b.top", "safebrowsing")]
        self.assertEqual(pending(labels, events, "2026-11-25", max_age=60), {"a.top": {"safebrowsing"}})

    def test_after_daily_window_only_every_seventh_day_until_weekly_limit(self):
        labels = [lab("d63.top", detected="2026-09-28"), lab("d64.top", detected="2026-09-27"),
                  lab("d182.top", detected="2026-06-01"), lab("d175.top", detected="2026-06-08")]
        got = pending(labels, [], "2026-11-30", max_age=60, weekly_until=180)
        self.assertEqual(sorted(got), ["d175.top", "d63.top"])

    def test_without_weekly_limit_behaves_as_before(self):
        self.assertEqual(pending([lab("d63.top", detected="2026-09-28")], [], "2026-11-30", max_age=60), {})

    def test_weekly_names_only_domains_past_the_daily_window(self):
        labels = [lab("d63.top", detected="2026-09-28"), lab("d7.top", detected="2026-11-23")]
        self.assertEqual(weekly(labels, "2026-11-30", max_age=60), {"d63.top"})

    def test_daily_window_boundaries(self):
        labels = [lab("d60.top", detected="2026-10-01"), lab("d61.top", detected="2026-09-30"),
                  lab("d62.top", detected="2026-09-29")]
        self.assertEqual(sorted(pending(labels, [], "2026-11-30", max_age=60, weekly_until=180)), ["d60.top"])
        self.assertEqual(weekly(labels[:1], "2026-11-30", max_age=60), set())

    def test_domain_flagged_twice_still_in_daily_window_is_not_weekly(self):
        labels = [lab("a.top", detected="2026-09-28"), lab("a.top", detected="2026-11-27"),
                  lab("p.top", detected="2026-09-28", public="true")]
        self.assertEqual(weekly(labels, "2026-11-30", max_age=60), set())
        self.assertEqual(pending(labels, [], "2026-11-30", max_age=60, weekly_until=180),
                         {"a.top": {"isp", "safebrowsing"}})


class TestNewEvents(unittest.TestCase):
    def test_records_first_isp_block_and_sb_flag(self):
        todo = {"a.top": {"isp", "safebrowsing"}, "b.top": {"safebrowsing"}, "c.top": {"isp"}}
        dns = {"a.top": "isp_blocked", "b.top": "isp_blocked", "c.top": "live"}
        threats = {"a.top": {"SOCIAL_ENGINEERING"}, "c.top": {"MALWARE"}}
        rows = new_events(todo, dns, threats, "2026-11-30")
        self.assertEqual([(r["domain"], r["source"]) for r in rows], [("a.top", "isp"), ("a.top", "safebrowsing")])
        self.assertEqual(rows[1]["evidence"], "SOCIAL_ENGINEERING")
        self.assertEqual(list(rows[0]), EVENT_FIELDS)

    def test_weekly_events_are_marked_in_evidence(self):
        rows = new_events({"a.top": {"isp", "safebrowsing"}}, {"a.top": "isp_blocked"},
                          {"a.top": {"MALWARE"}}, "2026-11-30", weekly={"a.top"})
        self.assertEqual([r["evidence"] for r in rows], ["isp_blocked;weekly", "MALWARE;weekly"])


class TestLeads(unittest.TestCase):
    def test_days_between_detection_and_public(self):
        labels = {"a.top": lab("a.top"), "b.top": lab("b.top", detected="2026-11-25")}
        events = [ev("a.top", "isp", "2026-12-03"), ev("b.top", "isp", "2026-11-30"), ev("a.top", "safebrowsing")]
        self.assertEqual(leads(labels, events), {"isp": [10, 5], "safebrowsing": [7]})

    def test_events_without_label_are_ignored(self):
        self.assertEqual(leads({}, [ev("x.top", "isp")]), {})


if __name__ == "__main__":
    unittest.main()
