"""重查已標記、標記時尚未公開的網域，記下第一次被 ISP 擋下或被 Safe Browsing 標記的日期。

標記後 1～max_age 天每天查；之後到 weekly_until 天只在標記後天數為 7 的倍數那天查（各網域分散在不同星期幾，
錯過的那週不補）。每週查到的事件 evidence 加 ;weekly，公開日可能比實際晚最多 6 天，領先天數因此偏多。"""
from datetime import date
from typing import AbstractSet, Dict, Iterable, List, Mapping, Set

EVENT_FIELDS = ["domain", "source", "public_at", "evidence"]
SOURCES = ("isp", "safebrowsing")
Row = Mapping[str, str]


def _age(detected_at: str, today: str) -> int:
    return (date.fromisoformat(today) - date.fromisoformat(detected_at)).days


def _due(age: int, max_age: int, weekly_until: int) -> bool:
    """今天該不該重查：每日期間內，或每週期間內且天數為 7 的倍數。"""
    return 0 < age <= max_age or (max_age < age <= weekly_until and age % 7 == 0)


def pending(labels: Iterable[Row], events: Iterable[Row], today: str, max_age: int,
            weekly_until: int = 0) -> Dict[str, Set[str]]:
    """網域 → 尚未記到公開日期的來源；只看標記時未公開、今天該重查者。"""
    seen = {(e["domain"], e["source"]) for e in events}
    todo: Dict[str, Set[str]] = {}
    for r in labels:
        missing = {s for s in SOURCES if (r["domain"], s) not in seen}
        if r["public_at_detection"] == "false" and _due(_age(r["detected_at"], today), max_age, weekly_until) \
                and missing:
            todo[r["domain"]] = missing
    return todo


def weekly(labels: Iterable[Row], today: str, max_age: int) -> Set[str]:
    """標記時未公開、已過每日重查期間的網域；同網域另有一筆仍在每日期間時不算（今天屬於每日重查）。"""
    ages = [(r["domain"], _age(r["detected_at"], today)) for r in labels if r["public_at_detection"] == "false"]
    return {d for d, a in ages if a > max_age} - {d for d, a in ages if 0 < a <= max_age}


def _event(domain: str, source: str, today: str, evidence: str) -> Dict[str, str]:
    return dict(zip(EVENT_FIELDS, [domain, source, today, evidence]))


def new_events(todo: Mapping[str, AbstractSet[str]], dns: Mapping[str, str],
               threats: Mapping[str, AbstractSet[str]], today: str,
               weekly: AbstractSet[str] = frozenset()) -> List[Dict[str, str]]:
    rows = []
    for d in sorted(todo):
        tag = ";weekly" if d in weekly else ""
        if "isp" in todo[d] and dns.get(d) == "isp_blocked":
            rows.append(_event(d, "isp", today, "isp_blocked" + tag))
        if "safebrowsing" in todo[d] and threats.get(d):
            rows.append(_event(d, "safebrowsing", today, "|".join(sorted(threats[d])) + tag))
    return rows


def leads(labels: Mapping[str, Row], events: Iterable[Row]) -> Dict[str, List[int]]:
    """來源 → 每筆「標記日 → 第一次公開日」的天數。"""
    out: Dict[str, List[int]] = {}
    for e in events:
        if e["domain"] in labels:
            out.setdefault(e["source"], []).append(_age(labels[e["domain"]]["detected_at"], e["public_at"]))
    return out
