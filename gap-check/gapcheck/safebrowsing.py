"""Google Safe Browsing Lookup API v4（threatMatches:find）查詢。"""
from __future__ import annotations

import json
import urllib.request
from typing import Callable, Dict, Iterable, Iterator, List, Sequence, Set

ENDPOINT = "https://safebrowsing.googleapis.com/v4/threatMatches:find"
MAX_BATCH = 500  # 官方文件：單次 POST 最多 500 個 URL
THREAT_TYPES = ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE", "POTENTIALLY_HARMFUL_APPLICATION"]

Post = Callable[[Dict], Dict]


def _entry(target: str) -> str:
    """網域查首頁；完整網址（曝光點取樣）原樣送出，才查得到只針對某個路徑的條目。"""
    return target if "://" in target else f"http://{target}/"


def build_body(hosts: Sequence[str]) -> Dict:
    return {
        "client": {"clientId": "gap-check", "clientVersion": "1.0"},
        "threatInfo": {
            "threatTypes": THREAT_TYPES,
            "platformTypes": ["ANY_PLATFORM"],
            "threatEntryTypes": ["URL"],
            "threatEntries": [{"url": _entry(h)} for h in hosts],
        },
    }


Threats = Dict[str, Set[str]]  # 網域 → threatType 集合


def match_key(url: str) -> str:
    """查詢結果的鍵：網址去掉 scheme 與結尾斜線（網域查詢時就是網域本身）。"""
    return url.split("://", 1)[-1].rstrip("/")


def parse_matches(resp: Dict) -> Threats:
    found: Threats = {}
    for m in resp.get("matches", []):
        found.setdefault(match_key(m["threat"]["url"]), set()).add(m["threatType"])
    return found


def _merge(a: Threats, b: Threats) -> Threats:
    return {h: a.get(h, set()) | b.get(h, set()) for h in set(a) | set(b)}


def error_message(body: bytes, limit: int = 200) -> str:
    """從 Google API 錯誤回應取出 status 與 message；非 JSON 時回傳截斷的原文。"""
    text = body.decode("utf-8", errors="replace")
    try:
        err = json.loads(text)["error"]
        return f"{err.get('status', err.get('code'))}: {err['message']}"
    except (ValueError, KeyError, TypeError):
        return text.strip()[:limit]


def chunks(items: Sequence, size: int) -> Iterator[List]:
    for i in range(0, len(items), size):
        yield list(items[i:i + size])


def lookup(hosts: Iterable[str], post: Post, batch_size: int = MAX_BATCH) -> Threats:
    flagged: Threats = {}
    for batch in chunks(list(hosts), batch_size):
        flagged = _merge(flagged, parse_matches(post(build_body(batch))))
    return flagged


def http_post(key: str, timeout: float = 30) -> Post:
    def post(body: Dict) -> Dict:
        headers = {"Content-Type": "application/json", "X-Goog-Api-Key": key}  # 金鑰不放 URL，避免出現在錯誤訊息
        req = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode(), headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
    return post
