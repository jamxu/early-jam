"""比較台灣 ISP DNS 與公共 DoH 的解析結果，判斷是否已被停止解析。

ISP DNS 直接查中華電信（168.95.1.1，備援 168.95.192.1），不依賴系統 DNS 設定，
所以 NAS runner（系統 DNS 是公共 DNS）也能查；只有 HiNet 線路上的機器才查得到。

只查 IPv4（A 紀錄），只有 AAAA 的網域會被算成 dead。
"""
from __future__ import annotations

import json
import secrets
import socket
import struct
import time
import urllib.parse
import urllib.request
from collections import Counter
from typing import Callable, Dict, FrozenSet, Iterable, Optional, Set, Tuple, TypeVar

DOH_ENDPOINT = "https://cloudflare-dns.com/dns-query?name={name}&type=A"
A_RECORD = 1
DOH_OK_STATUS = (0, 3)  # NOERROR、NXDOMAIN；其他（如 SERVFAIL）不可當成查無
RETRIES = 3
ISP_DNS_SERVERS = ("168.95.1.1", "168.95.192.1")  # 中華電信；台哥大、遠傳只回應自家用戶
ISP_DNS_TIMEOUT = 3.0
ISP_PROBE_HOST = "www.google.com"  # 一定解析得到：查不到代表 ISP DNS 不通，不是被擋
DNS_HEADER = struct.Struct(">HHHHHH")
DNS_RR = struct.Struct(">HHIH")  # type、class、TTL、rdlength
FLAG_QR, FLAG_TC, RCODE_MASK = 0x8000, 0x0200, 0x000F
MAX_LABEL = 63
IpSet = FrozenSet[str]
T = TypeVar("T")


def with_retry(fn: Callable[[], T], retries: int = RETRIES, delay: float = 0.5) -> T:
    for attempt in range(retries - 1):
        try:
            return fn()
        except Exception:  # noqa: BLE001 — 最後一次才往外拋
            time.sleep(delay * 2 ** attempt)
    return fn()


def parse_doh(resp: Dict) -> IpSet:
    if resp.get("Status") not in DOH_OK_STATUS:
        raise ValueError(f"DoH 回應狀態 {resp.get('Status')}")
    return frozenset(a["data"] for a in resp.get("Answer", []) if a.get("type") == A_RECORD)


def _fetch_doh(host: str, timeout: float) -> IpSet:
    url = DOH_ENDPOINT.format(name=urllib.parse.quote(host))
    req = urllib.request.Request(url, headers={"Accept": "application/dns-json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return parse_doh(json.load(resp))


def resolve_doh(host: str, timeout: float = 10) -> IpSet:
    return with_retry(lambda: _fetch_doh(host, timeout))


def build_query(host: str, qid: int) -> bytes:
    """A 紀錄查詢封包，要求遞迴解析。"""
    labels = host.rstrip(".").encode("ascii").split(b".")
    if any(not 0 < len(label) <= MAX_LABEL for label in labels):
        raise ValueError(f"無效的網域名稱：{host}")
    qname = b"".join(bytes([len(label)]) + label for label in labels) + b"\x00"
    return DNS_HEADER.pack(qid, 0x0100, 1, 0, 0, 0) + qname + struct.pack(">HH", A_RECORD, 1)


def _skip_name(data: bytes, pos: int) -> int:
    """跳過一個網域名稱（含壓縮指標），回傳下一個欄位的位置。"""
    while True:
        size = data[pos]
        if size & 0xC0 == 0xC0:
            return pos + 2
        if size == 0:
            return pos + 1
        pos += size + 1


def _check_header(data: bytes, qid: int) -> int:
    """驗證回應標頭，回傳答案筆數；拒絕、截斷或錯誤都拋 ValueError，不可當成查無。"""
    if len(data) < DNS_HEADER.size:
        raise ValueError("DNS 回應過短")
    rid, flags, qdcount, ancount, _, _ = DNS_HEADER.unpack_from(data)
    if rid != qid or not flags & FLAG_QR or flags & FLAG_TC or qdcount != 1:
        raise ValueError("DNS 回應與查詢不符或被截斷")
    if flags & RCODE_MASK not in DOH_OK_STATUS:
        raise ValueError(f"DNS 回應狀態 {flags & RCODE_MASK}")
    return ancount if flags & RCODE_MASK == 0 else 0


def parse_reply(data: bytes, qid: int) -> IpSet:
    count, found = _check_header(data, qid), set()
    try:
        pos = _skip_name(data, DNS_HEADER.size) + 4
        for _ in range(count):
            pos = _skip_name(data, pos)
            rtype, _, _, size = DNS_RR.unpack_from(data, pos)
            pos += DNS_RR.size
            if rtype == A_RECORD and size == 4:
                found.add(socket.inet_ntoa(data[pos:pos + 4]))
            pos += size
    except (IndexError, struct.error) as e:
        raise ValueError("DNS 回應格式錯誤") from e
    return frozenset(found)


def _ask(host: str, server: str, timeout: float) -> IpSet:
    qid = secrets.randbelow(0x10000)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.sendto(build_query(host, qid), (server, 53))
        return parse_reply(sock.recv(4096), qid)


def _ask_any(host: str, servers, timeout: float) -> IpSet:
    """依序問每台伺服器，第一個有效回應為準；全部失敗才拋出最後一個錯誤。"""
    error: Exception = OSError("沒有 ISP DNS 伺服器")
    for server in servers:
        try:
            return _ask(host, server, timeout)
        except (OSError, ValueError) as e:
            error = e
    raise error


def resolve_isp(host: str, servers=ISP_DNS_SERVERS, timeout: float = ISP_DNS_TIMEOUT,
                retries: int = RETRIES) -> IpSet:
    return with_retry(lambda: _ask_any(host, servers, timeout), retries)


def require_isp_dns() -> None:
    """開跑前確認 ISP DNS 查得到；不通時整批結果都會失真，直接中止。"""
    if not resolve_isp(ISP_PROBE_HOST):
        raise OSError(f"ISP DNS {ISP_DNS_SERVERS} 查不到 {ISP_PROBE_HOST}，不在 HiNet 線路上？")


def classify(isp: IpSet, public: IpSet, block_ips: Optional[Set[str]] = None) -> str:
    isp_real = isp - (block_ips or set())
    if not isp_real:
        return "isp_blocked" if public else "dead"
    if not public or isp_real & public:
        return "live"
    return "isp_differs"


def block_page_counts(pairs: Iterable[Tuple[IpSet, IpSet]]) -> Counter:
    """ISP 與公共 DNS 回答完全不同時 ISP 給的 IP 次數；排除公共 DNS 回答過的 IP（如 CDN）。"""
    pairs = list(pairs)
    public_ips = set().union(*(public for _, public in pairs))
    counts = Counter(ip for isp, public in pairs if isp and public and not isp & public for ip in isp)
    return Counter({ip: n for ip, n in counts.items() if ip not in public_ips})


def block_page_ips(pairs: Iterable[Tuple[IpSet, IpSet]], min_hosts: int) -> Set[str]:
    return {ip for ip, n in block_page_counts(pairs).items() if n >= min_hosts}
