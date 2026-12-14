import unittest

from gapcheck.safebrowsing import build_body, chunks, error_message, lookup, match_key, parse_matches


class TestSafeBrowsing(unittest.TestCase):
    def test_build_body_lists_each_host_as_url(self):
        body = build_body(["a.shop", "b.cc"])
        entries = body["threatInfo"]["threatEntries"]
        self.assertEqual(entries, [{"url": "http://a.shop/"}, {"url": "http://b.cc/"}])
        self.assertIn("SOCIAL_ENGINEERING", body["threatInfo"]["threatTypes"])

    def test_parse_matches_groups_threat_types_by_host(self):
        resp = {"matches": [
            {"threatType": "MALWARE", "threat": {"url": "http://a.shop/"}},
            {"threatType": "SOCIAL_ENGINEERING", "threat": {"url": "http://a.shop/"}},
            {"threatType": "MALWARE", "threat": {"url": "http://b.cc/"}},
        ]}
        self.assertEqual(parse_matches(resp), {"a.shop": {"MALWARE", "SOCIAL_ENGINEERING"}, "b.cc": {"MALWARE"}})

    def test_parse_empty_response(self):
        self.assertEqual(parse_matches({}), {})

    def test_chunks_respects_size(self):
        self.assertEqual(list(chunks([1, 2, 3, 4, 5], 2)), [[1, 2], [3, 4], [5]])

    def test_lookup_batches_and_merges(self):
        calls = []

        def fake_post(body):
            urls = [e["url"] for e in body["threatInfo"]["threatEntries"]]
            calls.append(urls)
            return {"matches": [{"threatType": "MALWARE", "threat": {"url": u}} for u in urls if "bad" in u]}

        flagged = lookup(["bad1.cc", "ok.cc", "bad2.cc"], fake_post, batch_size=2)
        self.assertEqual(flagged, {"bad1.cc": {"MALWARE"}, "bad2.cc": {"MALWARE"}})
        self.assertEqual(len(calls), 2)

    def test_error_message_from_google_json(self):
        body = b'{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}'
        self.assertEqual(error_message(body), "INVALID_ARGUMENT: API key not valid. Please pass a valid API key.")

    def test_error_message_falls_back_to_truncated_text(self):
        self.assertEqual(error_message(b"<html>Bad Gateway</html>"), "<html>Bad Gateway</html>")
        self.assertEqual(len(error_message(b"x" * 1000)), 200)
        self.assertEqual(error_message(b""), "")


    def test_full_links_are_sent_as_is_and_matched_without_scheme(self):
        entries = build_body(["https://a.shop/pay"])["threatInfo"]["threatEntries"]
        self.assertEqual(entries, [{"url": "https://a.shop/pay"}])
        resp = {"matches": [{"threatType": "MALWARE", "threat": {"url": "https://a.shop/pay"}}]}
        self.assertEqual(parse_matches(resp), {match_key("https://a.shop/pay"): {"MALWARE"}})
        self.assertEqual(match_key("https://a.shop/pay"), "a.shop/pay")

if __name__ == "__main__":
    unittest.main()
