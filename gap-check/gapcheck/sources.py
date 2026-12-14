"""讀取 165「遭停止解析涉詐網站」開放資料，正規化成主機名稱清單。"""
from __future__ import annotations

import csv
import io
import ipaddress
import json
import re
import sys
import urllib.request
from datetime import date, timedelta
from typing import Callable, List, NamedTuple, Optional, Tuple
from urllib.parse import urlsplit

# 警政署會換 data.gov.tw 的資源 ID（2026-12-10 一天換兩次），舊 ID 可能繼續回傳凍結的資料
# （57899B46… 停在 2026-10），所以每次下載前先查資料集目前列的網址；查不到才用下面的備用網址。
STOPPED_DATASET_URL = "https://data.gov.tw/api/v2/rest/dataset/176455"
STOPPED_CSV_URL = (
    "https://opdadm.moi.gov.tw/api/v1/no-auth/resource/api/dataset/"
    "29E8E643-88ED-4952-B21E-BD42A3B7108C/resource/3ED1C637-BCF8-44FD-97D3-F1D0BDCF1775/download"
)
STOPPED_DOWNLOAD_PREFIX = "https://opdadm.moi.gov.tw/"
DATASET_TIMEOUT = 15
STOPPED_MAX_LAG_DAYS = 45  # 每月清單通常在下個月初公布
USER_AGENT = "gap-check/1.0"  # data.gov.tw 對 Python 預設的 User-Agent 回 403
ROC_YEAR_OFFSET = 1911
HOST_PATTERN = re.compile(r"^[a-z0-9_-]+(\.[a-z0-9_-]+)+$")


class Record(NamedTuple):
    host: str
    month: str  # ISO YYYY-MM，政府公布停止解析的月份
    category: str


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _extract_host(text: str) -> str:
    try:
        host = urlsplit(text if "://" in text else f"http://{text}").hostname or ""
        return host.rstrip(".").encode("idna").decode("ascii")
    except (ValueError, UnicodeError):
        return ""


def normalize_host(raw: str) -> Optional[str]:
    """回傳小寫、punycode 的主機名稱；IP 或無法解析的字串回傳 None。"""
    host = _extract_host(raw.strip().lower())
    return host if HOST_PATTERN.match(host) and not _is_ip(host) else None


def roc_month_to_iso(value: str) -> str:
    if not (value.isdigit() and len(value) == 5):
        raise ValueError(f"非民國年月格式：{value!r}")
    return f"{int(value[:3]) + ROC_YEAR_OFFSET}-{value[3:]}"


def _to_record(row: List[str]) -> Optional[Record]:
    host = normalize_host(row[1]) if len(row) >= 3 else None
    try:
        return Record(host, roc_month_to_iso(row[0].strip()), row[2].strip()) if host else None
    except ValueError:
        return None  # 重複的表頭或壞掉的月份


def parse_stopped(text: str) -> List[Record]:
    """解析 CSV 全文；跳過壞列，同一主機出現多次時保留最早的月份。"""
    rows = csv.reader(io.StringIO(text.lstrip("﻿"), newline=""))
    next(rows, None)
    earliest = {}
    for record in filter(None, map(_to_record, rows)):
        if record.host not in earliest or record.month < earliest[record.host].month:
            earliest[record.host] = record
    return sorted(earliest.values(), key=lambda r: (r.month, r.host))


def latest_months(records: List[Record], n: int) -> List[Record]:
    if n < 1:
        raise ValueError("月份數必須 ≥ 1")
    months = sorted({r.month for r in records})[-n:]
    return [r for r in records if r.month in months]


def _fetch_dataset() -> dict:
    req = urllib.request.Request(STOPPED_DATASET_URL, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=DATASET_TIMEOUT) as resp:
        return json.load(resp)


def _listed(dataset: dict) -> Optional[str]:
    dist = (dataset.get("result") or {}).get("distribution") or []
    urls = (d.get("resourceDownloadUrl") for d in dist if isinstance(d, dict))
    return next((u for u in urls if isinstance(u, str) and u.startswith(STOPPED_DOWNLOAD_PREFIX)), None)


def stopped_url(fetch: Callable[[], dict] = _fetch_dataset) -> str:
    """165 清單目前的下載網址；查詢失敗或沒列出可用網址時回傳備用網址（警告寫到 stderr）。"""
    try:
        url = _listed(fetch())
    except (OSError, ValueError, AttributeError) as e:
        print(f"165 資料集查詢失敗（{type(e).__name__}），改用備用網址", file=sys.stderr)
        return STOPPED_CSV_URL
    if not url:
        print("165 資料集沒有列出下載網址，改用備用網址", file=sys.stderr)
    return url or STOPPED_CSV_URL


def _month_end(month: str) -> date:
    """'2026-10' → 2026-11-01（該月結束的那一刻）。"""
    y, m = map(int, month.split("-"))
    return date(y + m // 12, m % 12 + 1, 1)


def stopped_status(text: str, today: date) -> Tuple[bool, str]:
    """下載後的 stopped.csv 是否新鮮：最新月份結束後不超過 45 天（備用網址也可能凍結）。"""
    months = [r.month for r in parse_stopped(text)]
    if not months:
        return False, "stopped.csv: no rows with a month"
    due = _month_end(max(months)) + timedelta(days=STOPPED_MAX_LAG_DAYS)
    state = "" if today <= due else " — stale, check the 165 download URL"
    return today <= due, f"stopped.csv: latest {max(months)}, due by {due.isoformat()}{state}"

