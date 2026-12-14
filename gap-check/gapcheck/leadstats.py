"""/progress 第 04 節的兩個量測：領先時間中位數、比 Safe Browsing 早標記的比例。

領先時間：標記時尚未公開的網域，到第一次被 ISP 擋下、Safe Browsing 標記或外部名單收錄
（tools/lead-time.mjs 的 rows）的天數，三者取最早。純函式，不讀檔。
"""
import statistics
from collections import Counter
from datetime import date
from typing import Dict, Iterable, List, Mapping, Set, Tuple

Row = Mapping[str, str]


def first_rows(labels: Iterable[Row]) -> Dict[str, Row]:
    """網域 → 最早一次標記的那一列。"""
    out: Dict[str, Row] = {}
    for r in labels:
        if r.get("detected_at") and (r["domain"] not in out or r["detected_at"] < out[r["domain"]]["detected_at"]):
            out[r["domain"]] = r
    return out


def _pending(labels: Iterable[Row]) -> Dict[str, str]:
    """最早一次標記時尚未公開的網域 → 標記日。"""
    return {d: r["detected_at"] for d, r in first_rows(labels).items() if r["public_at_detection"] == "false"}


def _public_dates(events: Iterable[Row], listed: Iterable[Row]) -> List[Tuple[str, str, str]]:
    """(網域, 公開日, 來源)：ISP／Safe Browsing 重查事件加上外部名單收錄。"""
    return [(e["domain"], e["public_at"], e["source"]) for e in events] + \
        [(r["domain"], r["listed"], r["source"]) for r in listed]


def _earliest(pending: Mapping[str, str], dates: Iterable[Tuple[str, str, str]]) -> Dict[str, Tuple[str, str]]:
    first: Dict[str, Tuple[str, str]] = {}
    for domain, day, source in dates:
        if domain in pending and (domain not in first or day < first[domain][0]):
            first[domain] = (day, source)
    return first


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def lead_summary(labels: List[Row], events: Iterable[Row], listed: Iterable[Row]) -> dict:
    """{"n": 樣本數, "median": 領先天數中位數或 None, "by_source": 最早公開來源的筆數}。"""
    pending = _pending(labels)
    first = _earliest(pending, _public_dates(events, listed))
    days = [_days(pending[d], day) for d, (day, _) in first.items()]
    by_source = Counter(source for _, source in first.values())
    return {"n": len(days), "median": statistics.median(days) if days else None, "by_source": dict(by_source)}


def _sb_at_detection(labels: Iterable[Row]) -> Set[str]:
    """最早一次標記當下已被 Safe Browsing 標記的網域（evidence 的 sb= 不是 none）。"""
    rows = first_rows(labels).values()
    return {r["domain"] for r in rows if "sb=" in r.get("evidence", "") and "sb=none" not in r["evidence"]}


def sb_share(labels: List[Row], events: Iterable[Row]) -> Tuple[int, int]:
    """(Safe Browsing 比我們晚才標記的網域數, 我們和 Safe Browsing 都標記過的網域數)。"""
    pending = _pending(labels)
    later = {e["domain"] for e in events if e["source"] == "safebrowsing" and e["domain"] in pending}
    return len(later), len(later | _sb_at_detection(labels))
