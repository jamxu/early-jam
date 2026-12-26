import unittest

from gapcheck.nrdscore import BRAND_SUBSTRINGS, BRAND_TOKENS
from gapcheck.risklabel import (
    IMPERSONATION, LABEL_FIELDS, content_type, impersonates, is_public, label, make_row, sb_type,
)


class TestContentType(unittest.TestCase):
    def test_gambling_keywords(self):
        for d in ("toto88.com", "slot-gacor.xyz", "bet365tw.top", "mycasino.site", "togelhk.net", "sbobet1.cc"):
            self.assertEqual(content_type(d), "gambling", d)

    def test_adult_keywords(self):
        for d in ("bokepindo.xyz", "sex-cam.top", "porno80tw.site", "free-xxx.cc"):
            self.assertEqual(content_type(d), "adult", d)

    def test_no_false_positive_inside_ordinary_words(self):
        for d in ("betterhealth.com", "alphabet.shop", "essex-farm.uk", "sussex.io", "slothbear.org",
                  "totoro-fan.net", "judith.blog", "expertsexchange.com", "bettertogether.app"):
            self.assertIsNone(content_type(d), d)

    def test_tld_is_not_matched(self):
        self.assertIsNone(content_type("hello.bet"))


class TestImpersonates(unittest.TestCase):
    def test_brand_maps_to_165_category(self):
        self.assertEqual(impersonates("shopee-tw.top"), ("shopee", "電子商務"))
        self.assertEqual(impersonates("ctbc-bank.cc"), ("ctbc", "金融保險"))
        self.assertEqual(impersonates("myship-711.shop"), ("myship", "運輸倉儲"))
        self.assertEqual(impersonates("etag-pay.xyz"), ("etag", "政府機構與國營事業"))

    def test_token_and_digit_brands(self):
        self.assertEqual(impersonates("nhi-refund.top"), ("nhi", "政府機構與國營事業"))
        self.assertEqual(impersonates("a711pay.top"), ("711", "運輸倉儲"))
        self.assertIsNone(impersonates("online-store.com"))  # "line" 只做整個詞比對

    def test_no_brand(self):
        self.assertIsNone(impersonates("taiwan-qqpksite.com"))

    def test_every_nrdscore_brand_has_category(self):
        missing = (set(BRAND_SUBSTRINGS) | BRAND_TOKENS) - set(IMPERSONATION)
        self.assertEqual(missing, set())


class TestSbType(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(sb_type({"SOCIAL_ENGINEERING"}), "phishing")
        self.assertEqual(sb_type({"MALWARE"}), "malware")
        self.assertEqual(sb_type({"UNWANTED_SOFTWARE"}), "malware")
        self.assertEqual(sb_type({"MALWARE", "SOCIAL_ENGINEERING"}), "phishing")
        self.assertIsNone(sb_type(set()))


class TestLabel(unittest.TestCase):
    def test_safe_browsing_wins(self):
        self.assertEqual(label("slot88.top", {"brand"}, {"MALWARE"}), ("malware", "safebrowsing", "high"))

    def test_keyword_before_fraud(self):
        self.assertEqual(label("slot88tw.top", {"tw_token"}, set(), None, ["gambling"]), ("gambling", "keyword", "medium"))

    def test_fraud_features(self):
        for f in ("brand", "com_tw_imitation", "tw_token", "gov"):
            self.assertEqual(label("x.top", {f, "len<=6"}, set(), None, ["counterfeit"]), ("fraud", "nrdscore", "medium"), f)

    def test_name_rules_need_a_suspicious_signal_on_the_homepage(self):
        self.assertIsNone(label("slot88tw.top", {"tw_token"}, set()))
        self.assertIsNone(label("shopee-tw.top", {"brand"}, set(), None, []))

    def test_page_content_after_safe_browsing_before_name_rules(self):
        shop = ("shop_scam", ["cod", "order"])
        self.assertEqual(label("slot88.top", {"brand"}, set(), shop), ("shop_scam", "page", "medium"))
        self.assertEqual(label("x.top", set(), {"MALWARE"}, shop), ("malware", "safebrowsing", "high"))

    def test_name_score_alone_is_only_a_candidate(self):
        self.assertIsNone(label("poqma.yoga", {"tld=yoga", "len<=6"}, set()))
        self.assertIsNone(label("poqma.yoga", {"tld=yoga", "len<=6"}, set(), None, ["shop"]))


class TestPublicAndRow(unittest.TestCase):
    def test_is_public_any_signal(self):
        self.assertFalse(is_public(set(), "live", False))
        self.assertTrue(is_public({"MALWARE"}, "live", False))
        self.assertTrue(is_public(set(), "isp_blocked", False))
        self.assertTrue(is_public(set(), "dead", True))

    def test_make_row(self):
        row = make_row("shopee-tw.top", 6.5, {"brand", "tw_token"}, set(), "live", False, "2026-11-24",
                       signals=["counterfeit"])
        self.assertEqual(list(row), LABEL_FIELDS)
        self.assertEqual(row["risk_type"], "fraud")
        self.assertEqual(row["impersonates"], "電子商務")
        self.assertEqual(row["public_at_detection"], "false")
        self.assertIn("score=6.50", row["evidence"])
        self.assertIn("brand=shopee", row["evidence"])
        self.assertIn("signals=counterfeit", row["evidence"])
        self.assertEqual(row["reviewed_by"], "")

    def test_gambling_and_adult_do_not_impersonate(self):
        page = make_row("vb711.asia", 7.2, {"brand"}, set(), "live", False, "2026-11-24", ("gambling", ["สล็อต"]))
        name = make_row("slot711.top", 5.0, {"brand"}, set(), "live", False, "2026-11-24", signals=["gambling"])
        self.assertEqual((page["risk_type"], page["impersonates"]), ("gambling", ""))
        self.assertEqual((name["risk_type"], name["impersonates"]), ("gambling", ""))
        self.assertIn("brand=711", page["evidence"])

    def test_vape_shops_do_not_impersonate(self):
        row = make_row("711vape.com.tw", 5.0, {"brand"}, set(), "live", False, "2026-12-26",
                       ("illegal_goods", ["relx", "煙彈"]))
        self.assertEqual((row["risk_type"], row["impersonates"]), ("illegal_goods", ""))
        self.assertIn("page=relx|煙彈", row["evidence"])

    def test_make_row_with_page(self):
        row = make_row("a.top", 5.0, set(), set(), "live", False, "2026-11-24", ("false_ad", ["根治", "無副作用"]))
        self.assertEqual(row["risk_type"], "false_ad")
        self.assertIn("page=根治|無副作用", row["evidence"])

    def test_make_row_records_signal_words(self):
        row = make_row("a-taiwan.top", 5.0, {"tw_token"}, set(), "live", False, "2026-12-23",
                       signals=["gambling"], signal_words=("casino@/", "彩票@/game"))
        self.assertEqual((row["risk_type"], row["source"]), ("fraud", "nrdscore"))
        self.assertIn("signals=gambling; words=casino@/|彩票@/game;", row["evidence"])
        self.assertNotIn("words=", make_row("a-taiwan.top", 5.0, {"tw_token"}, set(), "live", False,
                                            "2026-12-23", signals=["gambling"])["evidence"])

    def test_make_row_records_subpage_url(self):
        row = make_row("a.top", 5.0, set(), set(), "live", False, "2026-11-24", ("shop_scam", ["cod", "order"]),
                       hit_url="http://a.top/buy")
        self.assertIn("page_url=http://a.top/buy", row["evidence"])

    def test_make_row_records_mobile_user_agent(self):
        row = make_row("a.top", 5.0, set(), set(), "live", False, "2026-11-24", ("shop_scam", ["cod", "order"]),
                       ua="mobile")
        self.assertIn("ua=mobile", row["evidence"])
        self.assertNotIn("ua=", make_row("a.top", 5.0, set(), set(), "live", False, "2026-11-24",
                                         ("shop_scam", ["cod", "order"]))["evidence"])

    def test_make_row_without_evidence_is_none(self):
        self.assertIsNone(make_row("poqma.yoga", 4.5, {"tld=yoga"}, set(), "live", False, "2026-11-24"))

    def test_make_row_records_candidate_date(self):
        row = make_row("a.top", 4.5, set(), {"MALWARE"}, "live", False, "2026-11-30", cand_since="2026-11-26")
        self.assertIn("cand=2026-11-26", row["evidence"])
        self.assertNotIn("cand=", make_row("a.top", 4.5, set(), {"MALWARE"}, "live", False, "2026-11-30")["evidence"])


if __name__ == "__main__":
    unittest.main()
