"""每個網站：首頁有實際內容才抓同網域連結頁面，最多 MAX_SUBPAGES 頁。"""
import io
import unittest
from unittest import mock

import daily_watch

HOME = ("<h1>台灣精品錶</h1><p>專營各式手錶與配件，歡迎參觀選購，門市位於台北市。</p>"
        + "".join(f'<a href="/p{i}">p{i}</a>' for i in range(15)))
SHOP = "<p>全館貨到付款 立即購買 限時搶購 今天下單明天到貨</p>"


def page(html, url="http://a.top/"):
    return html, url


class TestFetchSite(unittest.TestCase):
    def test_fetches_at_most_max_subpages_and_uses_their_content(self):
        pages = {"http://a.top/": HOME, "http://a.top/p3": SHOP}
        with mock.patch.object(daily_watch, "fetch_url", side_effect=lambda u, ua=daily_watch.USER_AGENT: page(pages.get(u, "<p>x</p>"), u)) as f:
            got = daily_watch.fetch_site("a.top")
        self.assertEqual(f.call_count, 1 + daily_watch.MAX_SUBPAGES)
        self.assertEqual((got.hit[0], got.hit_url), ("shop_scam", "http://a.top/p3"))

    def test_placeholder_homepage_fetches_nothing_else(self):
        with mock.patch.object(daily_watch, "fetch_url", return_value=page("<h1>This domain is for sale</h1>")) as f:
            got = daily_watch.fetch_site("a.top")
        self.assertEqual(f.call_count, 2)  # 預設 UA 沒有證據時再用手機 UA 抓一次
        self.assertFalse(got.has_content)

    def test_default_hit_skips_the_mobile_fetch(self):
        with mock.patch.object(daily_watch, "fetch_url", return_value=page(SHOP)) as f:
            got = daily_watch.fetch_site("a.top")
        self.assertEqual(f.call_count, 1)
        self.assertEqual((got.hit[0], got.ua), ("shop_scam", ""))

    def test_page_shown_only_to_phones_is_used_and_marked(self):
        fetch = lambda u, ua=daily_watch.USER_AGENT: page(SHOP if ua == daily_watch.MOBILE_UA else HOME)
        with mock.patch.object(daily_watch, "fetch_url", side_effect=fetch):
            got = daily_watch.fetch_site("a.top")
        self.assertEqual((got.hit[0], got.ua), ("shop_scam", "mobile"))

    def test_mobile_without_more_evidence_keeps_default(self):
        fetch = lambda u, ua=daily_watch.USER_AGENT: None if ua == daily_watch.MOBILE_UA else page(HOME)
        with mock.patch.object(daily_watch, "fetch_url", side_effect=fetch):
            got = daily_watch.fetch_site("a.top")
        self.assertEqual((got.has_content, got.ua), (True, ""))

    def test_malformed_link_does_not_stop_the_run(self):
        html = HOME + '<a href="http://[bad">x</a>'
        with mock.patch.object(daily_watch, "fetch_url", side_effect=lambda u, ua=daily_watch.USER_AGENT: page(html, u)):
            got = daily_watch.page_hits(["a.top", "b.top"], ["live", "live"])
        self.assertEqual([g.has_content for g in got], [True, True])

    def test_site_that_cannot_be_parsed_is_skipped_and_reported(self):
        real = daily_watch.site_evidence
        def parse(home, subs, host, urls):
            if host == "bad.top":
                raise ValueError("Exceeds the limit")  # Python 3.11 起：&# 後面接數千位數字
            return real(home, subs, host, urls)
        with mock.patch.object(daily_watch, "fetch_url", side_effect=lambda u, ua=daily_watch.USER_AGENT: page(SHOP, u)), \
                mock.patch.object(daily_watch, "site_evidence", side_effect=parse), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            got = daily_watch.page_hits(["bad.top", "b.top"], ["live", "live"])
        self.assertEqual((got[0], got[1].hit[0]), (daily_watch.NO_PAGE, "shop_scam"))
        self.assertIn("bad.top", err.getvalue())

    def test_unreachable_homepage(self):
        with mock.patch.object(daily_watch, "fetch_url", return_value=None):
            self.assertEqual(daily_watch.fetch_site("a.top"), daily_watch.NO_PAGE)


    def test_starts_from_the_given_link(self):
        with mock.patch.object(daily_watch, "fetch_url", return_value=page(SHOP)) as f:
            got = daily_watch.fetch_site("a.top", "https://a.top/pay")
        f.assert_called_once_with("https://a.top/pay", daily_watch.USER_AGENT)
        self.assertEqual(got.hit[0], "shop_scam")

    def test_false_ad_uses_the_domain_reached_after_redirects(self):
        ad = '<h1>台灣健康生活館</h1><p>歡迎參觀選購各式保健食品</p><a href="https://b.top/x">根治 無副作用</a>'
        for final, hit in (("https://b.top/", True), ("http://a.top/", False)):
            with mock.patch.object(daily_watch, "fetch_url", return_value=page(ad, final)):
                self.assertEqual(daily_watch.fetch_site("a.top").hit is not None, hit, final)

    def test_subpages_use_their_own_final_domain(self):
        ad = '<p>台灣健康生活館歡迎參觀選購各式保健食品</p><a href="https://b.top/x">根治 無副作用</a>'
        fetch = lambda u, ua=daily_watch.USER_AGENT: page(ad, "https://b.top/p3") if u.endswith("/p3") else page(HOME, u)
        with mock.patch.object(daily_watch, "fetch_url", side_effect=fetch):
            got = daily_watch.fetch_site("a.top")
        self.assertEqual((got.hit[0], got.hit_url), ("false_ad", "http://a.top/p3"))


class TestFetchUrl(unittest.TestCase):
    def test_returns_the_page_and_its_final_url(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value = resp
        resp.read.return_value = "內容".encode()
        resp.headers.get_content_charset.return_value = "utf-8"
        resp.geturl.return_value = "https://b.top/home"
        with mock.patch.object(daily_watch.urllib.request, "urlopen", return_value=resp):
            self.assertEqual(daily_watch.fetch_url("http://a.top/"), ("內容", "https://b.top/home"))

    def test_failure_is_none(self):
        for error in (OSError, OverflowError):  # OverflowError：連接埠數字過大
            with mock.patch.object(daily_watch.urllib.request, "urlopen", side_effect=error):
                self.assertIsNone(daily_watch.fetch_url("http://a.top/"))


if __name__ == "__main__":
    unittest.main()
