"""daily_watch.liveness_recheck：讀標記與事件、查在線、整檔換掉 liveness.csv。"""
import csv
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import daily_watch


def write(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(rows)


class LivenessRecheckTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.labels, self.events, self.live = (self.dir / n for n in ("labels.csv", "events.csv", "liveness.csv"))
        flag = {"domain": "a.shop", "risk_type": "shop_scam", "detected_at": "2026-12-10", "public_at_detection": "false"}
        write(self.labels, list(flag), [flag, {**flag, "domain": "b.shop"}])
        write(self.events, ["domain", "source", "public_at", "evidence"], [])
        patches = [mock.patch.object(daily_watch, "LABELS", self.labels),
                   mock.patch.object(daily_watch, "EVENTS", self.events),
                   mock.patch.object(daily_watch, "LIVENESS", self.live)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_checks_each_flag_and_rewrites_the_file(self):
        alive = lambda host, url, verify=True: host == "a.shop"
        with mock.patch.object(daily_watch, "site_alive", side_effect=alive) as check:
            text = daily_watch.liveness_recheck("2026-12-11")
        check.assert_any_call("b.shop", "https://b.shop/", verify=False)
        self.assertEqual(text, "標記在線檢查 2 筆：連不上 1 筆，其中已下線 0 筆")
        rows = list(csv.DictReader(self.live.open(encoding="utf-8")))
        self.assertEqual([(r["domain"], r["source"]) for r in rows],
                         [("a.shop", "checked"), ("b.shop", "checked"), ("b.shop", "down")])

    def test_every_site_down_is_treated_as_our_outage_and_not_written(self):
        flag = {"risk_type": "shop_scam", "detected_at": "2026-12-10", "public_at_detection": "false"}
        write(self.labels, ["domain", *flag], [{"domain": f"{i}.shop", **flag} for i in range(5)])
        with mock.patch.object(daily_watch, "site_alive", return_value=False):
            with self.assertRaises(ValueError):
                daily_watch.liveness_recheck("2026-12-11")
        self.assertFalse(self.live.exists())

    def test_nothing_due_leaves_the_file_alone(self):
        self.assertEqual(daily_watch.liveness_recheck("2026-12-10"), "標記在線檢查：無待查網域")
        self.assertFalse(self.live.exists())


if __name__ == "__main__":
    unittest.main()
