"""進度頁試辦表格的產生與發布前檢查。"""
import unittest

from progress_page import (assign, build_stats, check, input_paths, stats_from_reg_days, render_lead_rows, render_note, render_rows, replace_between,
                           apply_chart, apply_commitment, apply_contact_reviews, apply_ct_lead, apply_store_users, apply_exposure, apply_lead, apply_unblocked, apply_precision, apply_recall, render_precision_row, update_lead_rows, update_page)

DAYS = {"2026-11-19": {"a.top", "b.top", "x.top"}, "2026-11-23": {"c.top", "x.top"}}


def row(domain, kind, detected, public="false"):
    return {"domain": domain, "risk_type": kind, "detected_at": detected, "public_at_detection": public}


LABELS = [row("a.top", "fraud", "2026-11-24"), row("b.top", "suspicious_new", "2026-11-24", "true"),
          row("c.top", "fraud", "2026-11-24"), row("x.top", "adult", "2026-11-24"), row("zz.top", "fraud", "2026-11-24")]


class TestStats(unittest.TestCase):
    def test_assign_uses_earliest_registration_day_and_skips_unknown(self):
        got = assign(LABELS, DAYS)
        self.assertEqual(sorted(r["domain"] for r in got["2026-11-19"]), ["a.top", "b.top", "x.top"])
        self.assertEqual([r["domain"] for r in got["2026-11-23"]], ["c.top"])

    def test_build_stats_marks_catch_up_days(self):
        stats = build_stats(LABELS, DAYS)
        first, second = stats
        self.assertEqual((first["day"], first["flagged"], first["public"], first["catch_up"]), ("2026-11-19", 3, 1, True))
        self.assertEqual((second["day"], second["flagged"], second["catch_up"]), ("2026-11-23", 1, False))
        self.assertEqual(first["scored"], 3)


class TestCandidates(unittest.TestCase):
    CANDS = [{"domain": "x.top"}, {"domain": "zz.top"}]

    def test_counts_candidates_per_registration_day_and_later_flags(self):
        labels = LABELS + [dict(row("x.top", "gambling", "2026-11-29"), evidence="cand=2026-11-27; page=casino")]
        stats = build_stats(labels, DAYS, self.CANDS)
        self.assertEqual([(s["candidates"], s["promoted"]) for s in stats], [(1, 1), (0, 0)])

    def test_campaign_candidates_are_left_out(self):
        cands = self.CANDS + [{"domain": "c1.asia", "seed": "asia/aa"}, {"domain": "x2.top", "seed": "top/aa"}]
        labels = LABELS + [dict(row("x2.top", "phishing", "2026-11-29"), evidence="cand=2026-11-27")]
        stats = build_stats(labels, {**DAYS, "2026-11-19": DAYS["2026-11-19"] | {"c1.asia", "x2.top"}}, cands)
        self.assertEqual([(s["candidates"], s["promoted"]) for s in stats], [(1, 0), (0, 0)])
        self.assertEqual(stats_from_reg_days([], {"2026-11-19": 3},
                                             [{"domain": "c1.asia", "seed": "asia/aa", "reg_day": "2026-11-19"}])[0]
                         ["candidates"], 0)

    def test_defaults_to_no_candidates(self):
        self.assertEqual([s["candidates"] for s in build_stats(LABELS, DAYS)], [0, 0])

    def test_rows_show_candidates_with_later_flags_or_dash(self):
        labels = LABELS + [dict(row("x.top", "gambling", "2026-11-29"), evidence="cand=2026-11-27")]
        html = render_rows(build_stats(labels, DAYS, self.CANDS))
        self.assertIn('<td class="num">1 (1)</td>', html)
        self.assertIn('<td class="num">—</td>', html)
        self.assertIn('<td class="num"><strong>1 (1)</strong></td>', html)

    def test_note_explains_candidates(self):
        self.assertIn("re-fetched daily for 14 days", render_note(build_stats(LABELS, DAYS), []))


class TestCheck(unittest.TestCase):
    def test_rejects_more_than_daily_cap(self):
        with self.assertRaises(ValueError):
            check([{"day": "d", "scored": 70001, "flagged": 1, "public": 0}], previous_flagged=0)

    def test_rejects_shrinking_total(self):
        with self.assertRaises(ValueError):
            check([{"day": "d", "scored": 10, "flagged": 5, "public": 0}], previous_flagged=6)

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            check([], previous_flagged=0)


class TestRender(unittest.TestCase):
    def test_rows_include_total_and_star_for_catch_up(self):
        html = render_rows(build_stats(LABELS, DAYS))
        self.assertIn("2026-11-19*", html)
        self.assertIn("<strong>4</strong>", html)
        self.assertIn("3 flags not yet public", html)

    def test_note_without_lead_says_none_yet(self):
        self.assertIn("no lead time to report yet", render_note(build_stats(LABELS, DAYS), []))

    def test_note_with_lead_reports_median(self):
        self.assertIn("a median of 6 days", render_note(build_stats(LABELS, DAYS), [3, 6, 9]))

    def test_note_states_method_change(self):
        note = render_note(build_stats(LABELS, DAYS), [])
        self.assertIn("not directly comparable", note)
        self.assertIn("From runs on 2026-11-27", note)
        self.assertIn("not directly comparable", note)


class TestPage(unittest.TestCase):
    def test_replace_between_keeps_markers(self):
        html = "a<!-- auto:x -->old<!-- /auto:x -->b"
        self.assertEqual(replace_between(html, "x", "new"), "a<!-- auto:x -->new<!-- /auto:x -->b")

    def test_update_page_sets_dates(self):
        page = ('"dateModified": "2026-01-01"; Data as of 2026-01-01'
                "<!-- auto:pilot-rows -->r<!-- /auto:pilot-rows --><!-- auto:pilot-note -->n<!-- /auto:pilot-note -->")
        out = update_page(page, "ROWS", "NOTE", "2026-11-26")
        self.assertIn('"dateModified": "2026-11-26"', out)
        self.assertIn("Data as of 2026-11-26", out)
        self.assertIn("ROWS", out)

    def test_update_page_adds_candidates_header_once(self):
        page = ("<th>Already public when flagged</th><th>By risk type</th>"
                "<!-- auto:pilot-rows -->r<!-- /auto:pilot-rows --><!-- auto:pilot-note -->n<!-- /auto:pilot-note -->")
        once = update_page(page, "ROWS", "NOTE", "2026-11-26")
        twice = update_page(once, "ROWS", "NOTE", "2026-11-26")
        self.assertEqual(twice.count("<th>Candidates (later flagged)</th>"), 1)
        self.assertIn("<th>Candidates (later flagged)</th><th>By risk type</th>", twice)


class TestChart(unittest.TestCase):
    STATS = build_stats([{"domain": "x.top", "risk_type": "fraud", "detected_at": "2026-11-24", "public_at_detection": "false"}],
                        DAYS)

    def test_chart_block_is_filled_from_the_same_stats_as_the_table(self):
        page = "a<!-- auto:pilot-chart -->old<!-- /auto:pilot-chart -->b"
        out = apply_chart(page, self.STATS)
        self.assertNotIn("old", out)
        self.assertIn('<svg viewBox="0 0 820 330" role="img"', out)

    def test_page_without_the_chart_block_is_unchanged(self):
        self.assertEqual(apply_chart("no chart here", self.STATS), "no chart here")


class TestLeadRows(unittest.TestCase):
    def test_no_lead_yet_says_collecting(self):
        html = render_lead_rows({"n": 0, "median": None, "by_source": {}}, (0, 0))
        self.assertEqual(html.count("<tr>"), 2)
        self.assertEqual(html.count("Collecting"), 2)
        self.assertIn("no flag picked up yet", html)

    def test_small_sample_shows_numbers_but_stays_collecting(self):
        html = render_lead_rows({"n": 3, "median": 2, "by_source": {"cert-pl": 2, "isp": 1}}, (1, 4))
        self.assertIn("median 2 days so far (n = 3, first picked up by 2 CERT Polska, 1 Taiwan ISP DNS)", html)
        self.assertIn("1 of 4 so far", html)
        self.assertNotIn("Met", html)

    def test_full_sample_compares_with_target(self):
        html = render_lead_rows({"n": 30, "median": 8, "by_source": {"tw165": 30}}, (6, 40))
        self.assertIn('<span class="pill run">Met</span> median 8 days (n = 30', html)
        self.assertIn('<span class="pill wait">Below target</span> 15% (6 of 40)', html)

    def test_update_lead_rows_skips_pages_without_markers(self):
        self.assertEqual(update_lead_rows("no markers", "ROWS"), "no markers")
        page = "a<!-- auto:lead-rows -->old<!-- /auto:lead-rows -->b"
        self.assertIn("ROWS", update_lead_rows(page, "ROWS"))

    def test_apply_lead_keeps_page_when_lead_file_is_bad(self):
        import tempfile
        from pathlib import Path
        page = "a<!-- auto:lead-rows -->old<!-- /auto:lead-rows -->b"
        with tempfile.TemporaryDirectory() as d:
            for body in ("", "{}", '{"rows": [{"domain": "a.top"}]}'):
                bad = Path(d) / "lead.json"
                bad.write_text(body, encoding="utf-8")
                self.assertEqual(apply_lead(page, LABELS, [], bad, [], "2026-12-02"), page)

    def _good_lead(self, d):
        from pathlib import Path
        good = Path(d) / "lead.json"
        good.write_text('{"rows": []}', encoding="utf-8")
        return good

    PAGE = ("<!-- auto:lead-rows -->old<!-- /auto:lead-rows --><!-- auto:type-rows -->old<!-- /auto:type-rows -->"
            "<!-- auto:answer -->old<!-- /auto:answer -->"
            "snapshot <!-- auto:findings-date -->2026-11-29 <!-- auto:findings-rows -->old<!-- /auto:findings-rows -->")

    def test_apply_lead_also_refreshes_the_answer_and_findings(self):
        import tempfile
        labels = [row("n.top", "gambling", "2026-11-28")]
        with tempfile.TemporaryDirectory() as d:
            out = apply_lead(self.PAGE, labels, [], self._good_lead(d), [], "2026-12-02")
        self.assertIn("Status on 2026-12-02", out)
        self.assertIn("1 in 1 days", out)
        self.assertIn("<td>Gambling and adult</td><td>Taiwan ISP DNS</td>", out)
        self.assertIn("<!-- auto:findings-date -->2026-12-02", out)
        self.assertNotIn(">old<", out)

    def test_answer_precision_uses_the_flagged_types_like_section_04(self):
        # 標成 fraud、審核改 gambling 的站：頭條卡和第 04 節第 1 列都依標記當時的類型算進全審層
        import tempfile
        from gapcheck.review import corrected_labels
        labels = [row("f.top", "fraud", "2026-11-28"), row("p.top", "phishing", "2026-11-28")]
        reviews = [{"domain": "f.top", "detected_at": "2026-11-28", "verdict": "risky", "reviewed_by": "jamxu",
                    "reviewed_at": "2026-12-01", "risk_type": "gambling"},
                   {"domain": "p.top", "detected_at": "2026-11-28", "verdict": "benign", "reviewed_by": "jamxu",
                    "reviewed_at": "2026-12-01", "risk_type": ""}]
        with tempfile.TemporaryDirectory() as d:
            out = apply_lead(self.PAGE, corrected_labels(labels, reviews), [], self._good_lead(d), reviews,
                             "2026-12-02", flagged=labels)
        self.assertIn("People confirmed 1 of 2 reviewed flags as risky", out)

    def test_lead_file_latest_dates_mark_a_stale_list_as_waiting(self):
        import tempfile
        from pathlib import Path
        labels = [row("s.top", "shop_scam", "2026-11-28")]
        with tempfile.TemporaryDirectory() as d:
            lead = Path(d) / "lead.json"
            lead.write_text('{"rows": [], "latest": {"tw165": "2026-10-01"}}', encoding="utf-8")
            out = apply_lead(self.PAGE, labels, [], lead, [], "2026-12-03")
        self.assertIn("waiting for the next list (latest covers October 2026)", out)
        self.assertIn("waiting for Taiwan 165's next list", out)

    def test_broken_reviews_keep_the_answer_but_update_section_04(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            out = apply_lead(self.PAGE, LABELS, [], self._good_lead(d), None, "2026-12-02")
        self.assertNotIn("<!-- auto:lead-rows -->old", out)
        self.assertIn("<!-- auto:answer -->old", out)
        self.assertIn("2026-11-29", out)


class TestNoteAfterMethodChange(unittest.TestCase):
    def test_note_skips_the_comparison_with_earlier_days_when_none_are_left(self):
        days = {"2026-11-26": {"a.top", "b.top"}}
        note = render_note(build_stats([row("a.top", "gambling", "2026-11-27")], days), [])
        self.assertNotIn("not directly comparable", note)
        self.assertIn("must show evidence", note)
        self.assertIn("re-fetched daily for 14 days", note)


class TestPrecisionRow(unittest.TestCase):
    def test_no_review_yet_is_waiting(self):
        html = render_precision_row({"n": 0, "risky": 0, "unsure": 0, "precision": None, "lower": None})
        self.assertIn('<span class="pill wait">Waiting</span> no flag reviewed by a person yet', html)

    def test_under_fifty_shows_numbers_but_stays_collecting(self):
        html = render_precision_row({"n": 18, "risky": 15, "unsure": 2, "precision": 15 / 18, "lower": 0.61})
        self.assertIn("Collecting", html)
        self.assertIn("83% so far, 95% lower bound 61% (15 of 18; 2 unsure left out)", html)

    def test_fifty_compares_lower_bound_with_target(self):
        met = render_precision_row({"n": 50, "risky": 45, "unsure": 0, "precision": 0.9, "lower": 0.786})
        below = render_precision_row({"n": 50, "risky": 37, "unsure": 0, "precision": 0.74, "lower": 0.605})
        self.assertIn('<span class="pill run">Met</span>', met)
        self.assertIn('<span class="pill wait">Below target</span>', below)

    def test_scam_share_is_shown_next_to_the_risky_share(self):
        html = render_precision_row({"n": 50, "risky": 45, "unsure": 0, "precision": 0.9, "lower": 0.786}, scams=20)
        self.assertIn("20 of the 45 risky ones still scam types after review (44%)", html)


class TestSampledPrecision(unittest.TestCase):
    """批次 L：賭博、色情、違禁品抽樣審核，精確率分層計算、合計加權（2026-12-26）。"""
    LABELS = [row("f.top", "fraud", "2026-12-20"), row("p.top", "phishing", "2026-12-20")] + \
        [row(f"g{i}.top", "gambling", "2026-12-20") for i in range(8)]

    @staticmethod
    def review(domain, verdict, risk_type=""):
        return {"domain": domain, "detected_at": "2026-12-20", "verdict": verdict, "reviewed_by": "jamxu",
                "reviewed_at": "2026-12-26", "risk_type": risk_type}

    def rows(self, reviews):
        from progress_page import render_precision_rows
        return render_precision_rows(self.LABELS, reviews)

    def test_main_row_counts_only_flags_reviewed_in_full(self):
        html = self.rows([self.review("f.top", "risky"), self.review("p.top", "benign"), self.review("g0.top", "risky")])
        main = html.split("</tr>")[0]
        self.assertIn("(1 of 2)", main)
        self.assertIn("1 of the 1 risky ones still scam types after review", main)

    def test_sampled_row_is_labelled_an_estimate(self):
        html = self.rows([self.review("f.top", "risky"), self.review("g0.top", "risky"), self.review("g1.top", "benign")])
        sampled = html.split("</tr>")[1]
        self.assertIn("random sample", sampled)
        self.assertIn("50% so far, 95% lower bound", sampled)
        self.assertIn("(1 of 2 sampled from 8 flags)", sampled)

    def test_total_is_weighted_by_flag_counts_not_added_up(self):
        html = self.rows([self.review("f.top", "risky"), self.review("p.top", "benign"), self.review("g0.top", "risky")])
        total = html.split("</tr>")[2]
        self.assertIn("90%", total)  # (2 × 50% + 8 × 100%) / 10；直接相加會是 2/3

    def test_nothing_sampled_yet_waits(self):
        html = self.rows([self.review("f.top", "risky")])
        self.assertIn("none of the 8 flags sampled yet", html.split("</tr>")[1])

    def test_broken_review_file_skips_only_the_precision_row(self):
        import tempfile
        from pathlib import Path
        page = "a<!-- auto:precision-row -->old<!-- /auto:precision-row -->b"
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "review-bad.csv").mkdir()  # 開檔必定失敗（IsADirectoryError），不受 Python 版本的 csv 行為影響
            self.assertEqual(apply_precision(page, LABELS, Path(d)), page)


class TestRecallRow(unittest.TestCase):
    """--recall：tools/tw165-month.mjs 的 165 最新月份，第 04 節「Recall against 165」列每天重算。"""
    PAGE = "a<!-- auto:recall-row -->old<!-- /auto:recall-row -->b"
    MODEL = {"tld=top": 5.0}

    def run_with(self, payload, nrd_files=(), page=None):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "tw165.json"
            path.write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")
            nrd = Path(d) / "nrd"
            nrd.mkdir()
            for day, names in nrd_files:
                (nrd / f"{day}.txt").write_text(names, encoding="utf-8")
            return apply_recall(page or self.PAGE, LABELS, [{"domain": "c.com"}], path, nrd, self.MODEL)

    def test_rewrites_the_row_from_the_newest_165_month(self):
        got = self.run_with({"month": "2026-11", "domains": ["a.top", "c.com", "z.com"]}, [("2026-11-20", "z.com\n")])
        self.assertIn("1 of 3 (November 2026); 1 more were JamBrowser candidates.", got)
        self.assertIn("1 were in the new-domain feed JamBrowser scans (1 days available, 2026-11-20 to 2026-11-20)", got)
        self.assertNotIn("-->old<!--", got)

    def test_broken_or_empty_165_data_keeps_the_row(self):
        self.assertEqual(self.run_with("not json"), self.PAGE)
        self.assertEqual(self.run_with({"month": None, "domains": []}), self.PAGE)
        self.assertEqual(self.run_with({"month": "2026/11", "domains": ["a.top"]}), self.PAGE)

    def test_page_without_the_marker_is_unchanged(self):
        self.assertEqual(self.run_with({"month": "2026-11", "domains": ["a.top"]}, page="no marker"), "no marker")


class TestCtLeadRow(unittest.TestCase):
    """--ct：NAS /ct 的 CT 檔對 /nrd 的新註冊清單，第 04 節 CT 提早時間列每天重算。"""
    PAGE = "a<!-- auto:ct-lead-row -->old<!-- /auto:ct-lead-row -->b"

    def run_with(self, with_ct=True, page=None):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            ct, nrd = Path(d) / "ct", Path(d) / "nrd"
            nrd.mkdir()
            (nrd / "2026-12-08.txt").write_text("a.top\n", encoding="utf-8")
            if with_ct:
                ct.mkdir()
                (ct / "2026-12-07.csv").write_text("seen_utc,domain\n2026-12-07T01:30:00.000Z,a.top\n", encoding="utf-8")
            return apply_ct_lead(page or self.PAGE, [row("a.top", "fraud", "2026-12-09")], ct, nrd)

    def test_rewrites_the_row_from_ct_and_feed_files(self):
        got = self.run_with()
        self.assertIn("1 flags since 2026-12-08: median 48 hours earlier", got)
        self.assertNotIn("-->old<!--", got)

    def test_missing_ct_data_keeps_the_row(self):
        self.assertEqual(self.run_with(with_ct=False), self.PAGE)

    def test_a_broken_ct_file_keeps_the_row(self):
        # 壞檔的例外依 Python 版本而異（3.9 的 csv 讀到 NUL 會拋 csv.Error，3.11 起照讀），所以直接模擬各種例外
        import csv
        from unittest import mock
        for error in (csv.Error("line contains NUL"), UnicodeDecodeError("utf-8", b"", 0, 1, "bad"), OSError("gone"),
                      KeyError("domain"), AttributeError("x"), TypeError("x")):
            with self.subTest(error=type(error).__name__), mock.patch("progress_page.ct_lead", side_effect=error):
                self.assertEqual(self.run_with(), self.PAGE)


class TestExposureRow(unittest.TestCase):
    """--exposure：exposure-sync pull 拉回的樣本與事件，第 04 節曝光點取樣列每天重算。"""
    PAGE = "a<!-- auto:exposure-row -->old<!-- /auto:exposure-row -->b"

    def run_with(self, samples=None, page=None):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            if samples is not None:
                (Path(d) / "samples.csv").write_text(samples, encoding="utf-8")
                (Path(d) / "events.csv").write_text("host,source,at,evidence\n", encoding="utf-8")
            return apply_exposure(page or self.PAGE, Path(d))

    def test_rewrites_the_row_from_pulled_samples(self):
        got = self.run_with("host,cofacts_scam,sampled_at,lag_days,sb,dns,page_hit,jam_label\n"
                            "a.top,true,2026-12-10,3,,live,shop_scam,unlisted\n")
        self.assertIn("1 links sampled 2026-12-10 to 2026-12-10", got)
        self.assertNotIn("-->old<!--", got)

    def test_missing_or_empty_samples_keep_the_row(self):
        self.assertEqual(self.run_with(), self.PAGE)
        self.assertEqual(self.run_with("host,cofacts_scam,sampled_at,lag_days\n"), self.PAGE)

    def test_a_broken_file_keeps_the_row(self):
        self.assertEqual(self.run_with("host,sampled_at\na.top,not-a-date\n"), self.PAGE)


class TestCofactsExtensionRow(unittest.TestCase):
    """--exposure 目錄裡的 samples.csv 加上 review-*.csv：第 04 節 Cofacts 擴充功能離線測試列每天重算。"""
    PAGE = "a<!-- auto:cofacts-extension-row -->old<!-- /auto:cofacts-extension-row -->b"
    SAMPLES = "host,sampled_at,sb,dns,page_hit,jam_label\na.top,2026-12-10,,live,shop_scam,unlisted\n"

    def run_with(self, samples=None, review=None):
        import tempfile
        from pathlib import Path
        from progress_page import apply_cofacts_extension
        with tempfile.TemporaryDirectory() as d:
            if samples is not None:
                (Path(d) / "samples.csv").write_text(samples, encoding="utf-8")
            if review is not None:
                (Path(d) / "review-exposure-20261214.csv").write_text(review, encoding="utf-8")
            return apply_cofacts_extension(self.PAGE, Path(d))

    def test_counts_reviews_found_next_to_the_samples(self):
        got = self.run_with(self.SAMPLES, "host,review_verdict,review_risk_type\na.top,,shop_scam\n")
        self.assertIn("1 of 50 samples checked by a person", got)
        self.assertNotIn("-->old<!--", got)

    def test_no_reviews_yet_still_shows_collecting(self):
        self.assertIn("0 of 50", self.run_with(self.SAMPLES))

    def test_reads_reviews_pulled_from_the_cloud(self):
        import tempfile
        from pathlib import Path
        from progress_page import apply_cofacts_extension
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "samples.csv").write_text(self.SAMPLES, encoding="utf-8")
            (Path(d) / "reviews-cloud.csv").write_text("host,review_verdict,review_risk_type\na.top,,shop_scam\n",
                                                       encoding="utf-8")
            self.assertIn("1 of 50", apply_cofacts_extension(self.PAGE, Path(d)))

    def test_the_macs_review_file_wins_over_an_older_cloud_copy(self):
        import tempfile
        from pathlib import Path
        from progress_page import _exposure_reviews
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "review-exposure-20261214.csv").write_text("host,review_verdict,review_risk_type\na.top,,fraud\n",
                                                                  encoding="utf-8")
            (Path(d) / "reviews-cloud.csv").write_text("host,review_verdict,review_risk_type\na.top,benign,\n",
                                                       encoding="utf-8")
            rows = _exposure_reviews(Path(d))
            self.assertEqual(rows[-1]["review_risk_type"], "fraud")  # 同網域後讀的覆蓋先讀的

    def test_missing_or_broken_samples_keep_the_row(self):
        self.assertEqual(self.run_with(), self.PAGE)
        self.assertEqual(self.run_with("host\n"), self.PAGE)


class TestUnblockedRow(unittest.TestCase):
    """第 04 節在線且未被擋的天數列：讀 liveness.csv；還沒有在線紀錄或審核檔有問題時保留原樣。"""
    PAGE = "a<!-- auto:unblocked-row -->old<!-- /auto:unblocked-row -->b"
    FLAG = {"domain": "a.shop", "risk_type": "shop_scam", "detected_at": "2026-12-12", "public_at_detection": "false"}
    LIVE = [{"domain": "a.shop", "source": "checked", "at": "2026-12-13", "evidence": "2026-12-20"}]
    REVIEW = [{"domain": "a.shop", "detected_at": "2026-12-12", "verdict": "risky"}]

    def test_rewrites_the_row_once_checks_have_started(self):
        got = apply_unblocked(self.PAGE, [self.FLAG], [], self.LIVE, self.REVIEW, "2026-12-20")
        self.assertIn("8 days in all across 1 confirmed flags", got)
        self.assertNotIn("-->old<!--", got)

    def test_keeps_the_row_before_any_check_or_without_reviews(self):
        self.assertEqual(apply_unblocked(self.PAGE, [self.FLAG], [], [], self.REVIEW, "2026-12-20"), self.PAGE)
        self.assertEqual(apply_unblocked(self.PAGE, [self.FLAG], [], self.LIVE, None, "2026-12-20"), self.PAGE)


class TestCommitmentStatus(unittest.TestCase):
    """第 04 節每日承諾狀態：讀 jam-site/commitments/index.json；還沒有承諾或檔案壞掉時保留原樣。"""
    PAGE = "a<!-- auto:commitment-status -->old<!-- /auto:commitment-status -->b"
    INDEX = {"format": "jam-flags-index/1", "started": "2026-12-14",
             "latest": {"day": "2026-12-20", "root": "ab" * 32, "leaves": 450, "ots": True, "tsr": True},
             "days": [{"day": "2026-12-14"}, {"day": "2026-12-20"}]}

    def site(self, index=None, key=False):
        import json
        import tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        if index is not None:
            (d / "commitments").mkdir()
            (d / "commitments" / "index.json").write_text(index if isinstance(index, str) else json.dumps(index))
        if key:
            (d / "keys").mkdir()
            (d / "keys" / "jam-signing.pub.pem").write_text("-----BEGIN PUBLIC KEY-----\n")
        return d

    def test_shows_the_latest_day_with_links_to_the_files_and_the_key(self):
        got = apply_commitment(self.PAGE, self.site(self.INDEX, key=True))
        for part in ("since 2026-12-14", "2026-12-20", "450 flags", "abababababababab", "OpenTimestamps", "RFC 3161",
                     'href="commitments/index.json"', 'href="commitments/2026-12-20.json"', 'href="keys/jam-signing.pub.pem"'):
            self.assertIn(part, got)
        # 站內連結用相對路徑，跟其他頁一致；jam-site 的連結測試會把 /x 當成檔案系統根目錄而失敗
        self.assertNotIn('href="/', got)
        self.assertNotIn("-->old<!--", got)

    def test_names_a_missing_timestamp_and_leaves_out_a_missing_key(self):
        index = dict(self.INDEX, latest=dict(self.INDEX["latest"], ots=False))
        got = apply_commitment(self.PAGE, self.site(index))
        self.assertIn("OpenTimestamps did not answer", got)
        self.assertNotIn("jam-signing.pub.pem", got)

    def test_keeps_the_page_without_commitments_or_with_a_broken_index(self):
        self.assertEqual(apply_commitment(self.PAGE, self.site()), self.PAGE)
        self.assertEqual(apply_commitment(self.PAGE, self.site("{not json")), self.PAGE)
        self.assertEqual(apply_commitment(self.PAGE, self.site({"latest": None})), self.PAGE)


class TestStoreUsers(unittest.TestCase):
    """第 04 節 Chrome 商店使用者數：讀 tools/store-users.mjs 的 JSON；沒有或壞掉時保留原樣。"""
    PAGE = "a<!-- auto:store-users-row -->old<!-- /auto:store-users-row -->b"

    def path(self, payload):
        import json
        import tempfile
        from pathlib import Path
        p = Path(tempfile.mkdtemp()) / "store.json"
        if payload is not None:
            p.write_text(payload if isinstance(payload, str) else json.dumps(payload))
        return p

    def test_shows_the_store_figure_with_the_date_and_a_link(self):
        got = apply_store_users(self.PAGE, self.path({"checked": "2026-12-30", "users": "1,234"}))
        for part in ("1,234 users", "2026-12-30", "Measured", "chromewebstore.google.com/detail/scam-jammer/"):
            self.assertIn(part, got)
        self.assertNotIn("-->old<!--", got)

    def test_says_the_store_shows_no_count_yet(self):
        got = apply_store_users(self.PAGE, self.path({"checked": "2026-12-25", "users": None}))
        self.assertIn("does not show a user count yet", got)
        self.assertIn("Collecting", got)

    def test_escapes_the_store_value(self):
        got = apply_store_users(self.PAGE, self.path({"checked": "2026-12-25", "users": "<b>1</b>"}))
        self.assertNotIn("<b>1", got)
        self.assertIn("&lt;b&gt;1", got)

    def test_keeps_the_page_without_a_file_or_with_a_broken_one(self):
        self.assertEqual(apply_store_users(self.PAGE, self.path(None)), self.PAGE)
        self.assertEqual(apply_store_users(self.PAGE, self.path("{not json")), self.PAGE)
        self.assertEqual(apply_store_users(self.PAGE, self.path({"users": "1"})), self.PAGE)


class TestContactReviews(unittest.TestCase):
    """第 04 節聯絡方式誤標率（批次 J）：讀 tools/contact-review.mjs stats 的 JSON；達標前不進擴充功能。"""
    PAGE = "a<!-- auto:contact-review-row -->old<!-- /auto:contact-review-row -->b"

    def path(self, payload):
        import json
        import tempfile
        from pathlib import Path
        p = Path(tempfile.mkdtemp()) / "contacts.json"
        if payload is not None:
            p.write_text(payload if isinstance(payload, str) else json.dumps(payload))
        return p

    def stats(self, correct, wrong, unsure=0, listed=33):
        return {"checked": "2026-12-26", "listed": listed, "reviewed": correct + wrong + unsure,
                "correct": correct, "wrong": wrong, "unsure": unsure}

    def test_waits_before_any_review(self):
        got = apply_contact_reviews(self.PAGE, self.path(self.stats(0, 0)))
        for part in ("Waiting", "33 listed", "browser extension"):
            self.assertIn(part, got)

    def test_collects_below_30_decided_and_leaves_unsure_out(self):
        got = apply_contact_reviews(self.PAGE, self.path(self.stats(20, 2, unsure=3)))
        for part in ("Collecting", "91% so far", "20 of 22", "3 unsure left out", "2 wrong"):
            self.assertIn(part, got)

    def test_met_when_the_lower_bound_clears_70_percent_on_30(self):
        got = apply_contact_reviews(self.PAGE, self.path(self.stats(30, 1)))
        self.assertIn("Met", got)
        self.assertIn("95% lower bound", got)

    def test_below_target_when_the_lower_bound_misses(self):
        got = apply_contact_reviews(self.PAGE, self.path(self.stats(20, 10)))
        self.assertIn("Below target", got)

    def test_keeps_the_page_without_a_file_or_with_a_broken_one(self):
        self.assertEqual(apply_contact_reviews(self.PAGE, self.path(None)), self.PAGE)
        self.assertEqual(apply_contact_reviews(self.PAGE, self.path("{not json")), self.PAGE)
        self.assertEqual(apply_contact_reviews(self.PAGE, self.path({"correct": 1})), self.PAGE)


class TestCloudData(unittest.TestCase):
    """--data：CI 從雲端資料表拉回的 CSV，註冊日已由 Mac 算好（reg_day），掃描量在 days.json。"""
    SCORED = {"2026-11-19": 3, "2026-11-23": 2}

    @staticmethod
    def with_reg(rows):
        reg = {"a.top": "2026-11-19", "b.top": "2026-11-19", "x.top": "2026-11-19", "c.top": "2026-11-23"}
        return [dict(r, reg_day=reg.get(r["domain"], "")) for r in rows]

    def test_reg_day_stats_match_the_registration_file_stats(self):
        cands = [{"domain": "x.top"}, {"domain": "zz.top"}]
        labels = LABELS + [dict(row("x.top", "gambling", "2026-11-29"), evidence="cand=2026-11-27")]
        self.assertEqual(stats_from_reg_days(self.with_reg(labels), self.SCORED, self.with_reg(cands)),
                         build_stats(labels, DAYS, cands))

    def test_scored_day_without_flags_still_gets_a_row(self):
        cands = [{"domain": "n.top", "reg_day": "2026-12-01"}]
        stats = stats_from_reg_days(self.with_reg(LABELS), dict(self.SCORED, **{"2026-12-01": 70000}), cands)
        last = stats[-1]
        self.assertEqual((last["day"], last["scored"], last["flagged"], last["public"], last["candidates"], last["catch_up"]),
                         ("2026-12-01", 70000, 0, 0, 1, False))
        self.assertIn("<td class=\"num\">2026-12-01</td><td class=\"num\">70,000</td><td class=\"num\">0</td>", render_rows(stats))
        self.assertIn("<td>—</td></tr>", render_rows(stats))
        check(stats, sum(s["flagged"] for s in stats))  # 0 筆標記的日子通過範圍檢查，總數不變

    def test_registration_file_day_without_flags_still_gets_a_row(self):
        stats = build_stats(LABELS, dict(DAYS, **{"2026-12-01": {"q.top"}}))
        self.assertEqual([(s["day"], s["flagged"]) for s in stats], [("2026-11-19", 3), ("2026-11-23", 1), ("2026-12-01", 0)])

    def test_day_without_a_scored_count_fails_the_range_check(self):
        stats = stats_from_reg_days(self.with_reg(LABELS), {"2026-11-19": 3})
        with self.assertRaises(ValueError):
            check(stats, 0)

    def test_data_dir_switches_every_input(self):
        from pathlib import Path
        default, cloud = input_paths([]), input_paths(["--data", "/tmp/w"])
        self.assertEqual(default["labels"], Path("out/watch/labels.csv"))
        self.assertIsNone(default["days"])
        self.assertEqual({k: str(v) for k, v in cloud.items()},
                         {"labels": "/tmp/w/labels.csv", "events": "/tmp/w/public_events.csv",
                          "candidates": "/tmp/w/candidates.csv", "reviews": "/tmp/w", "days": "/tmp/w/days.json",
                          "liveness": "/tmp/w/liveness.csv"})
        self.assertEqual(default["liveness"], Path("out/watch/liveness.csv"))


if __name__ == "__main__":
    unittest.main()

