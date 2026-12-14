"""每個網站：首頁有實際內容才抓同網域連結頁面，最多 MAX_SUBPAGES 頁。"""
import unittest
from unittest import mock

import daily_watch

HOME = ("<h1>台灣精品錶</h1><p>專營各式手錶與配件，歡迎參觀選購，門市位於台北市。</p>"
        + "".join(f'<a href="/p{i}">p{i}</a>' for i in range(15)))
SHOP = "<p>全館貨到付款 立即購買 限時搶購 今天下單明天到貨</p>"


class TestFetchSite(unittest.TestCase):
    def test_fetches_at_most_max_subpages_and_uses_their_content(self):
        pages = {"http://a.top/": HOME, "http://a.top/p3": SHOP}
        with mock.patch.object(daily_watch, "fetch_url", side_effect=lambda u, ua=daily_watch.USER_AGENT: pages.get(u, "<p>x</p>")) as f:
            got = daily_watch.fetch_site("a.top")
        self.assertEqual(f.call_count, 1 + daily_watch.MAX_SUBPAGES)
        self.assertEqual((got.hit[0], got.hit_url), ("shop_scam", "http://a.top/p3"))

    def test_placeholder_homepage_fetches_nothing_else(self):
        with mock.patch.object(daily_watch, "fetch_url", return_value="<h1>This domain is for sale</h1>") as f:
            got = daily_watch.fetch_site("a.top")
        self.assertEqual(f.call_count, 2)  # 預設 UA 沒有證據時再用手機 UA 抓一次
        self.assertFalse(got.has_content)

    def test_default_hit_skips_the_mobile_fetch(self):
        with mock.patch.object(daily_watch, "fetch_url", return_value=SHOP) as f:
            got = daily_watch.fetch_site("a.top")
        self.assertEqual(f.call_count, 1)
        self.assertEqual((got.hit[0], got.ua), ("shop_scam", ""))

    def test_page_shown_only_to_phones_is_used_and_marked(self):
        fetch = lambda u, ua=daily_watch.USER_AGENT: SHOP if ua == daily_watch.MOBILE_UA else HOME
        with mock.patch.object(daily_watch, "fetch_url", side_effect=fetch):
            got = daily_watch.fetch_site("a.top")
        self.assertEqual((got.hit[0], got.ua), ("shop_scam", "mobile"))

    def test_mobile_without_more_evidence_keeps_default(self):
        fetch = lambda u, ua=daily_watch.USER_AGENT: None if ua == daily_watch.MOBILE_UA else HOME
        with mock.patch.object(daily_watch, "fetch_url", side_effect=fetch):
            got = daily_watch.fetch_site("a.top")
        self.assertEqual((got.has_content, got.ua), (True, ""))

    def test_unreachable_homepage(self):
        with mock.patch.object(daily_watch, "fetch_url", return_value=None):
            self.assertEqual(daily_watch.fetch_site("a.top"), daily_watch.NO_PAGE)


    def test_starts_from_the_given_link(self):
        with mock.patch.object(daily_watch, "fetch_url", return_value=SHOP) as f:
            got = daily_watch.fetch_site("a.top", "https://a.top/pay")
        f.assert_called_once_with("https://a.top/pay", daily_watch.USER_AGENT)
        self.assertEqual(got.hit[0], "shop_scam")

if __name__ == "__main__":
    unittest.main()
