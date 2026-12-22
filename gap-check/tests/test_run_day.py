"""候選分流：新候選沒證據寫入 candidates.csv，舊候選出現證據才標記並記下列入日。"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import daily_watch

OLD = [{"domain": "old.top", "score": "4.40", "first_seen": "2026-11-20"},
       {"domain": "stale.top", "score": "4.90", "first_seen": "2026-11-01"}]


def fake_build(todo, stopped, today, since):
    calls.append((todo, since))
    return [{"domain": d, "evidence": since.get(d, "")} if d in ("hit.top", "old.top") else None for d, _ in todo]


class TestRunDay(unittest.TestCase):
    def setUp(self):
        global calls
        calls = []

    @mock.patch.object(daily_watch, "build_rows", side_effect=fake_build)
    @mock.patch.object(daily_watch, "read_csv", return_value=OLD)
    @mock.patch.object(daily_watch, "labeled_domains", return_value={"done.top"})
    @mock.patch.object(daily_watch, "candidates", return_value=[("hit.top", 5.0), ("quiet.top", 4.3)])
    def test_split(self, cands, *_):
        rows, cand_rows, promoted, _ = daily_watch.run_day([], None, set(), "2026-11-22")
        self.assertEqual(cands.call_args[0][2], {"done.top", "old.top", "stale.top"})
        self.assertEqual(calls[0][0], [("hit.top", 5.0), ("quiet.top", 4.3)])
        self.assertEqual(calls[1][0], [("old.top", 4.4)])
        self.assertEqual(calls[1][1], {"old.top": "2026-11-20"})
        self.assertEqual([r["domain"] for r in rows], ["hit.top", "old.top"])
        self.assertEqual([r["domain"] for r in cand_rows], ["quiet.top"])
        self.assertEqual(cand_rows[0]["first_seen"], "2026-11-22")
        self.assertEqual(promoted, 1)

    def test_candidates_are_rechecked_for_five_days(self):
        self.assertEqual(daily_watch.CANDIDATE_DAYS, 5)

    @mock.patch.object(daily_watch, "OLD_BATCH", 1)
    @mock.patch.object(daily_watch, "build_rows", side_effect=fake_build)
    @mock.patch.object(daily_watch, "labeled_domains", return_value=set())
    @mock.patch.object(daily_watch, "candidates", return_value=[("quiet.top", 4.3)])
    def test_old_candidates_stop_at_the_time_budget_newest_first(self, *_):
        old = [{"domain": f"o{i}.top", "score": "4.40", "first_seen": f"2026-11-2{i}"} for i in range(1, 4)]
        clock = {"now": 0.0}

        def build_then_run_out(todo, stopped, today, since):
            clock["now"] = daily_watch.RUN_BUDGET + 1 if since else 10.0  # 第一批舊候選抓完就超時
            return fake_build(todo, stopped, today, since)
        with mock.patch.object(daily_watch, "read_csv", return_value=old), \
                mock.patch.object(daily_watch, "build_rows", side_effect=build_then_run_out), \
                mock.patch.object(daily_watch.time, "monotonic", side_effect=lambda: clock["now"]):
            _, cand_rows, _, note = daily_watch.run_day([], None, set(), "2026-11-24")
        self.assertEqual([c[0] for c in calls], [[("quiet.top", 4.3)], [("o3.top", 4.4)]])
        self.assertEqual([r["domain"] for r in cand_rows], ["quiet.top"])
        self.assertIn("舊候選重抓 1／3 筆（超過時間上限，其餘 2 筆留到隔天）", note)


SEED_DAY = ["aaaaaa.asia", "bbbbbb.asia", "cccccc.asia", "dddddd.asia", "eeeeee.asia"]


def seed_build(todo, stopped, today, since):
    calls.append((todo, since))
    sources = {"aaaaaa.asia": "safebrowsing", "bbbbbb.asia": "page", "cccccc.asia": "safebrowsing"}
    return [{"domain": d, "source": sources[d], "evidence": ""} if d in sources else None for d, _ in todo]


class TestPageWorkers(unittest.TestCase):
    def test_pages_use_their_own_pool_size(self):
        self.assertGreater(daily_watch.PAGE_WORKERS, daily_watch.DNS_WORKERS)
        with mock.patch.object(daily_watch, "ThreadPoolExecutor", wraps=daily_watch.ThreadPoolExecutor) as pool, \
                mock.patch.object(daily_watch, "fetch_site", return_value=daily_watch.NO_PAGE):
            daily_watch.page_hits(["a.top"], ["live"])
        pool.assert_called_once_with(max_workers=daily_watch.PAGE_WORKERS)


class TestCampaign(unittest.TestCase):
    def setUp(self):
        global calls
        calls = []

    @mock.patch.object(daily_watch, "score", return_value=1.0)
    @mock.patch.object(daily_watch, "build_rows", side_effect=seed_build)
    @mock.patch.object(daily_watch, "read_csv", return_value=[])
    @mock.patch.object(daily_watch, "labeled_domains", return_value=set())
    @mock.patch.object(daily_watch, "candidates", return_value=[("aaaaaa.asia", 5.0), ("bbbbbb.asia", 5.0)])
    def test_seeds_spread_to_same_shape_names(self, *_):
        rows, cand_rows, _, note = daily_watch.run_day(SEED_DAY, None, set(), "2026-11-26")
        self.assertEqual(calls[1][0], [("cccccc.asia", 1.0), ("dddddd.asia", 1.0), ("eeeeee.asia", 1.0)])
        self.assertEqual([r["domain"] for r in rows], ["aaaaaa.asia", "bbbbbb.asia", "cccccc.asia"])
        self.assertEqual([(r["domain"], r["seed"]) for r in cand_rows],
                         [("dddddd.asia", "asia/aaaaaa"), ("eeeeee.asia", "asia/aaaaaa")])
        self.assertIn("擴散：種子 2 筆，1 群，新擴散 3 筆（當天標記 1 筆）", note)

    @mock.patch.object(daily_watch, "build_rows", side_effect=fake_build)
    @mock.patch.object(daily_watch, "read_csv", return_value=OLD)
    @mock.patch.object(daily_watch, "labeled_domains", return_value=set())
    @mock.patch.object(daily_watch, "candidates", return_value=[("hit.top", 5.0)])
    def test_no_seed_group_means_one_pass(self, *_):
        daily_watch.run_day(["hit.top"], None, set(), "2026-11-26")
        self.assertEqual(len(calls), 1)


class TestAppendRows(unittest.TestCase):
    FIELDS = ["domain", "score", "first_seen", "seed"]

    def write(self, text: str) -> Path:
        path = Path(tempfile.mkdtemp()) / "candidates.csv"
        path.write_text(text, encoding="utf-8")
        return path

    def test_follows_the_pulled_header_order(self):
        path = self.write("domain,score,first_seen,reg_day,seed\nold.top,4.5,2026-11-25,2026-11-24,\n")
        daily_watch.append_rows([dict(zip(self.FIELDS, ["n.asia", "1.00", "2026-12-03", "asia/a"]))], path, self.FIELDS)
        self.assertEqual(daily_watch.read_csv(path)[1],
                         {"domain": "n.asia", "score": "1.00", "first_seen": "2026-12-03", "reg_day": "", "seed": "asia/a"})

    def test_adds_a_missing_column_to_an_old_file(self):
        path = self.write("domain,score,first_seen\nold.top,4.5,2026-11-25\n")
        daily_watch.append_rows([dict(zip(self.FIELDS, ["n.asia", "1.00", "2026-12-03", "asia/a"]))], path, self.FIELDS)
        rows = daily_watch.read_csv(path)
        self.assertEqual([(r["domain"], r["seed"]) for r in rows], [("old.top", ""), ("n.asia", "asia/a")])

    def test_new_file_gets_the_given_fields(self):
        path = Path(tempfile.mkdtemp()) / "x.csv"
        daily_watch.append_rows([{"domain": "a.top", "score": "1", "first_seen": "d", "seed": ""}], path, self.FIELDS)
        self.assertEqual(path.read_text(encoding="utf-8").splitlines()[0], "domain,score,first_seen,seed")


class TestWithCt(unittest.TestCase):
    """CT 網域併入當天清單；只從 CT 來的網域另外計數，CT 資料不存在時照舊只跑 NRD。"""

    def test_merges_ct_domains_and_reports_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "2026-12-05.csv").write_text(
                "seen_utc,domain,host,score,reasons,issuer,log,registered\n"
                "t,early.top,early.top,5,x,y,z,2026-12-04\nt,nrd.top,nrd.top,5,x,y,z,2026-12-04\n", encoding="utf-8")
            domains, only_ct, note = daily_watch.with_ct(["nrd.top"], set(), "2026-12-05", "2026-12-06", Path(tmp))
        self.assertEqual(domains, ["nrd.top", "early.top"])
        self.assertEqual(only_ct, {"early.top"})
        self.assertIn("讀入 2 筆", note)
        self.assertIn("不在新註冊清單 1 筆", note)

    def test_without_ct_data_the_nrd_list_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = daily_watch.with_ct(["nrd.top"], set(), "2026-12-05", "2026-12-06", Path(tmp, "absent"))
            empty = daily_watch.with_ct(["nrd.top"], set(), "2026-12-05", "2026-12-06", Path(tmp))
        self.assertEqual(missing[:2], (["nrd.top"], set()))
        self.assertIn("找不到", missing[2])
        self.assertEqual(empty[:2], (["nrd.top"], set()))
        self.assertIn("沒有可併入", empty[2])

    def test_ct_result_counts_flags_and_candidates_from_ct_only(self):
        rows = [{"domain": "early.top"}, {"domain": "nrd.top"}]
        cands = [{"domain": "quiet.top"}, {"domain": "nrd2.top"}]
        self.assertEqual(daily_watch.ct_result({"early.top", "quiet.top"}, rows, cands), "（只從 CT 來：標記 1 筆、新候選 1 筆）")


if __name__ == "__main__":
    unittest.main()
