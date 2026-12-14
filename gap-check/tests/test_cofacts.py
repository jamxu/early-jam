import unittest

from gapcheck.cofacts import POPULAR_MIN, clean_url, host_of, is_web_domain, new_samples, popular_hosts

CREATED = {"a1": "2026-11-30T10:00:00.000Z", "a2": "2026-12-01T09:00:00.000Z", "a3": "2026-12-02T08:00:00.000Z",
           "old": "2026-11-01T00:00:00.000Z"}


def link(article, url, normalized=""):
    return (article, url, normalized)


class UrlTest(unittest.TestCase):
    def test_host_drops_www_and_lowercases(self):
        self.assertEqual(host_of("https://WWW.Evil-Shop.top/a?b=1"), "evil-shop.top")

    def test_host_drops_trailing_dot(self):
        self.assertEqual(host_of("https://evil.top./a"), "evil.top")

    def test_bad_url_has_no_host(self):
        self.assertEqual(host_of("http://[bad"), "")
        self.assertEqual(host_of("not a url"), "")

    def test_clean_url_drops_query_and_fragment(self):
        self.assertEqual(clean_url("https://evil.top/pay?phone=0912345678&t=x#top"), "https://evil.top/pay")

    def test_clean_url_drops_user_and_password_but_keeps_port(self):
        self.assertEqual(clean_url("https://me:secret@Evil.top:8443/pay"), "https://evil.top:8443/pay")


class PopularTest(unittest.TestCase):
    def test_hosts_in_many_articles_are_popular(self):
        links = [link(f"n{i}", "https://youtube.com/watch") for i in range(POPULAR_MIN)] + [link("x", "https://rare.top")]
        self.assertEqual(popular_hosts(links), {"youtube.com"})

    def test_one_article_linking_twice_counts_once(self):
        links = [link("n1", "https://a.top/1"), link("n1", "https://a.top/2")]
        self.assertEqual(popular_hosts(links, min_articles=2), set())


class NewSamplesTest(unittest.TestCase):
    def test_takes_rare_hosts_after_since_using_the_unfolded_url(self):
        links = [link("a1", "https://bit.ly/x", "https://scam.top/login?id=1"), link("old", "https://older.top")]
        rows = new_samples(CREATED, links, scam_ids=set(), since="2026-11-15", seen=set(), popular={"bit.ly"})
        self.assertEqual([(r["host"], r["url"], r["created_at"]) for r in rows],
                         [("scam.top", "https://scam.top/login", "2026-11-30")])

    def test_skips_popular_and_already_sampled_hosts(self):
        links = [link("a1", "https://youtube.com/x"), link("a2", "https://seen.top"), link("a3", "https://fresh.top")]
        rows = new_samples(CREATED, links, set(), "2026-11-15", seen={"seen.top"}, popular={"youtube.com"})
        self.assertEqual([r["host"] for r in rows], ["fresh.top"])

    def test_keeps_each_host_once_from_its_earliest_article(self):
        links = [link("a3", "https://dup.top/b"), link("a1", "https://dup.top/a")]
        rows = new_samples(CREATED, links, set(), "2026-11-15", set(), set())
        self.assertEqual([(r["url"], r["created_at"]) for r in rows], [("https://dup.top/a", "2026-11-30")])

    def test_marks_hosts_cofacts_tagged_as_scam(self):
        links = [link("a1", "https://x.top"), link("a2", "https://y.top")]
        rows = new_samples(CREATED, links, scam_ids={"a2"}, since="2026-11-15", seen=set(), popular=set())
        self.assertEqual({r["host"]: r["cofacts_scam"] for r in rows}, {"x.top": "", "y.top": "true"})

    def test_caps_each_day(self):
        created = {f"d{i}": "2026-12-01T00:00:00.000Z" for i in range(5)}
        links = [link(f"d{i}", f"https://h{i}.top") for i in range(5)]
        self.assertEqual(len(new_samples(created, links, set(), "2026-11-15", set(), set(), per_day=3)), 3)

    def test_links_of_unknown_or_hidden_articles_are_ignored(self):
        rows = new_samples(CREATED, [link("blocked", "https://x.top")], set(), "2026-11-15", set(), set())
        self.assertEqual(rows, [])


    def test_ip_addresses_and_other_schemes_are_not_sampled(self):
        links = [link("a1", "http://192.168.1.1/admin"), link("a2", "line://ti/p/x"), link("a3", "https://ok.top")]
        rows = new_samples(CREATED, links, set(), "2026-11-15", set(), set())
        self.assertEqual([r["host"] for r in rows], ["ok.top"])

    def test_shorthand_ips_and_local_names_are_not_sampled(self):
        for url in ("http://127.1/", "http://0x7f.1/", "http://010.0.0.1/", "http://192.168.1/", "http://nas.local/",
                    "http://printer.lan/", "http://a.localhost/", "http://a.top:99999/"):
            self.assertFalse(is_web_domain(url), url)
        self.assertTrue(is_web_domain("https://xn--g2xz4g3ysqif.shop/"))

if __name__ == "__main__":
    unittest.main()
