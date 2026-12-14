import unittest

import struct
from unittest import mock

from gapcheck import dnscheck
from gapcheck.dnscheck import block_page_ips, build_query, classify, parse_doh, parse_reply, require_isp_dns, resolve_isp


class TestParseDoh(unittest.TestCase):
    def test_extracts_a_records_only(self):
        resp = {"Status": 0, "Answer": [{"type": 5, "data": "x.cdn."}, {"type": 1, "data": "1.2.3.4"}]}
        self.assertEqual(parse_doh(resp), frozenset({"1.2.3.4"}))

    def test_nxdomain_is_empty(self):
        self.assertEqual(parse_doh({"Status": 3}), frozenset())

    def test_servfail_raises_instead_of_looking_dead(self):
        with self.assertRaises(ValueError):
            parse_doh({"Status": 2})


class TestClassify(unittest.TestCase):
    def test_dead_when_nobody_resolves(self):
        self.assertEqual(classify(frozenset(), frozenset()), "dead")

    def test_blocked_when_only_isp_fails(self):
        self.assertEqual(classify(frozenset(), frozenset({"1.1.1.1"})), "isp_blocked")

    def test_blocked_when_isp_returns_block_page(self):
        self.assertEqual(classify(frozenset({"9.9.9.9"}), frozenset({"1.1.1.1"}), {"9.9.9.9"}), "isp_blocked")

    def test_dead_when_isp_only_returns_block_page(self):
        self.assertEqual(classify(frozenset({"9.9.9.9"}), frozenset(), {"9.9.9.9"}), "dead")

    def test_live_when_answers_overlap(self):
        self.assertEqual(classify(frozenset({"1.1.1.1"}), frozenset({"1.1.1.1", "2.2.2.2"})), "live")

    def test_differs_when_disjoint_without_block_page(self):
        self.assertEqual(classify(frozenset({"3.3.3.3"}), frozenset({"1.1.1.1"})), "isp_differs")

    def test_isp_only_counts_as_live(self):
        self.assertEqual(classify(frozenset({"3.3.3.3"}), frozenset()), "live")


class TestBlockPageIps(unittest.TestCase):
    def test_finds_ip_shared_by_many_disjoint_answers(self):
        pairs = [(frozenset({"9.9.9.9"}), frozenset({f"1.1.1.{i}"})) for i in range(5)]
        pairs.append((frozenset({"3.3.3.3"}), frozenset({"4.4.4.4"})))
        self.assertEqual(block_page_ips(pairs, min_hosts=3), {"9.9.9.9"})

    def test_ignores_ip_seen_in_any_public_answer(self):
        pairs = [(frozenset({"9.9.9.9"}), frozenset({f"1.1.1.{i}"})) for i in range(5)]
        pairs.append((frozenset({"5.5.5.5"}), frozenset({"9.9.9.9"})))
        self.assertEqual(block_page_ips(pairs, min_hosts=3), set())

    def test_ignores_ips_shared_with_public_answer(self):
        pairs = [(frozenset({"9.9.9.9"}), frozenset({"9.9.9.9"})) for _ in range(5)]
        self.assertEqual(block_page_ips(pairs, min_hosts=3), set())


if __name__ == "__main__":
    unittest.main()


def reply(qid, rcode=0, answers=(), flags=0x8180, query=None):
    """組一個 DNS 回應：問題區沿用查詢，答案名稱用指標 0xC00C 指回問題。"""
    question = (query or build_query("a.tw", qid))[12:]
    head = struct.pack(">HHHHHH", qid, flags | rcode, 1, len(answers), 0, 0)
    body = b"".join(struct.pack(">HHHIH", 0xC00C, t, 1, 60, len(d)) + d for t, d in answers)
    return head + question + body


class TestDnsWire(unittest.TestCase):
    def test_query_encodes_labels_and_a_type(self):
        q = build_query("www.example.tw", 0x1234)
        self.assertEqual(q[:4], bytes([0x12, 0x34, 0x01, 0x00]))
        self.assertEqual(q[12:], b"\x03www\x07example\x02tw\x00\x00\x01\x00\x01")

    def test_query_rejects_overlong_label(self):
        with self.assertRaises(ValueError):
            build_query("a" * 64 + ".tw", 1)

    def test_reply_collects_a_records_after_cname(self):
        data = reply(7, answers=[(5, b"\xc0\x0c"), (1, bytes([1, 2, 3, 4])), (1, bytes([5, 6, 7, 8]))])
        self.assertEqual(parse_reply(data, 7), frozenset({"1.2.3.4", "5.6.7.8"}))

    def test_nxdomain_is_empty(self):
        self.assertEqual(parse_reply(reply(7, rcode=3), 7), frozenset())

    def test_refused_raises_instead_of_looking_blocked(self):
        with self.assertRaises(ValueError):
            parse_reply(reply(7, rcode=5), 7)

    def test_wrong_id_raises(self):
        with self.assertRaises(ValueError):
            parse_reply(reply(8), 7)

    def test_truncated_reply_raises(self):
        with self.assertRaises(ValueError):
            parse_reply(reply(7, flags=0x8380), 7)

    def test_header_without_question_raises_value_error(self):
        with self.assertRaises(ValueError):
            parse_reply(struct.pack(">HHHHHH", 7, 0x8180, 1, 1, 0, 0), 7)

    def test_short_packet_raises(self):
        with self.assertRaises(ValueError):
            parse_reply(b"\x00\x07", 7)


class TestResolveIsp(unittest.TestCase):
    @mock.patch.object(dnscheck, "_ask", side_effect=[OSError("timeout"), frozenset({"1.2.3.4"})])
    def test_falls_back_to_second_server(self, ask):
        self.assertEqual(resolve_isp("a.tw", ("10.0.0.1", "10.0.0.2"), retries=1), frozenset({"1.2.3.4"}))
        self.assertEqual([c.args[1] for c in ask.call_args_list], ["10.0.0.1", "10.0.0.2"])

    @mock.patch.object(dnscheck, "_ask", side_effect=OSError("timeout"))
    def test_raises_when_every_server_fails(self, _):
        with self.assertRaises(OSError):
            resolve_isp("a.tw", ("10.0.0.1", "10.0.0.2"), retries=1)

    def test_default_servers_are_chunghwa(self):
        self.assertEqual(dnscheck.ISP_DNS_SERVERS, ("168.95.1.1", "168.95.192.1"))


class TestRequireIspDns(unittest.TestCase):
    @mock.patch.object(dnscheck, "resolve_isp", return_value=frozenset())
    def test_empty_answer_for_probe_raises(self, _):
        with self.assertRaises(OSError):
            require_isp_dns()

    @mock.patch.object(dnscheck, "resolve_isp", return_value=frozenset({"1.2.3.4"}))
    def test_answer_for_probe_passes(self, _):
        require_isp_dns()
