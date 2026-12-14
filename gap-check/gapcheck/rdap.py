"""用 RDAP 註冊日期估算「網域註冊 → 被政府停止解析」的空窗期。

列入月份只有月精度，因此空窗期以區間表示：(月初 - 註冊日, 月底 - 註冊日)。
"""
from __future__ import annotations

import calendar
import json
import statistics
import urllib.request
from collections import Counter
from datetime import date
from typing import Dict, List, Optional, Tuple

RDAP_ENDPOINT = "https://rdap.org/domain/{domain}"
SECOND_LEVEL_SUFFIXES = {
    "com.tw", "net.tw", "org.tw", "idv.tw", "gov.tw", "edu.tw", "com.cn", "net.cn", "com.hk",
    "co.uk", "co.jp", "com.au", "com.sg", "com.my", "com.br", "co.kr", "com.ph", "com.vn",
}
SHARED_HOSTING_SUFFIXES = {
    "workers.dev", "pages.dev", "github.io", "vercel.app", "netlify.app", "herokuapp.com",
    "blogspot.com", "firebaseapp.com", "web.app", "azurewebsites.net", "wixsite.com",
    "eu.cc", "us.kg", "eu.org", "pp.ua",  # 免費子網域服務
}
BUCKETS = [(7, "≤7 天"), (30, "8–30 天"), (90, "31–90 天"), (365, "91–365 天")]
OLDEST_BUCKET = "> 365 天"
Lag = Tuple[int, int]


def base_domain(host: str) -> Optional[str]:
    """近似可註冊網域；共用託管平台的子網域沒有自己的註冊日期，回傳 None。"""
    labels = host.split(".")
    if ".".join(labels[-2:]) in SHARED_HOSTING_SUFFIXES:
        return None
    size = 3 if ".".join(labels[-2:]) in SECOND_LEVEL_SUFFIXES else 2
    return ".".join(labels[-size:])


def registration_date(resp: Dict) -> Optional[date]:
    dates = [e["eventDate"][:10] for e in resp.get("events", []) if e.get("eventAction") == "registration"]
    return date.fromisoformat(dates[0]) if dates else None


def fetch_rdap(domain: str, timeout: float = 30) -> Dict:
    # .org（PIR）的 RDAP 會以 403 擋下 Python-urllib 預設 User-Agent
    headers = {"Accept": "application/rdap+json", "User-Agent": "gap-check/1.0"}
    req = urllib.request.Request(RDAP_ENDPOINT.format(domain=domain), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def lag_range(month: str, registered: date) -> Lag:
    year, mon = map(int, month.split("-"))
    first, last = date(year, mon, 1), date(year, mon, calendar.monthrange(year, mon)[1])
    return (first - registered).days, (last - registered).days


def _mid(lag: Lag) -> float:
    return (lag[0] + lag[1]) / 2


def bucket(lag: Lag) -> str:
    return next((label for limit, label in BUCKETS if _mid(lag) <= limit), OLDEST_BUCKET)


def summarize_lags(lags: List[Lag]) -> Dict:
    return {
        "n": len(lags),
        "median_mid": statistics.median(map(_mid, lags)) if lags else None,
        "buckets": dict(Counter(map(bucket, lags))),
    }


def format_lags(s: Dict) -> str:
    lines = [f"有註冊日期的網域：{s['n']:,}，空窗期中位數約 {s['median_mid']:.0f} 天（月中估計）"]
    order = [label for _, label in BUCKETS] + [OLDEST_BUCKET]
    lines += [f"  {k}：{s['buckets'].get(k, 0):,}（{s['buckets'].get(k, 0) / s['n']:.1%}）" for k in order]
    return "\n".join(lines)
