"""同批網域擴散（campaign）：已確認的網域當種子，同註冊日、同 TLD、同名稱型態的其他網域列為候選。

只憑名稱型態精確率約 12%（2026-11-24 的「6 個字母＋.asia」780 個，Safe Browsing 之後標記 94 個），
所以只當候選、不直接標記；之後照一般候選每日查網站證據與 Safe Browsing（docs/roadmap.md 批次 B）。
"""
import re
from collections import Counter
from datetime import date
from typing import AbstractSet, Dict, Iterable, List, Mapping, Sequence, Tuple

from gapcheck.nrdscore import split_name

SEED_SOURCES = {"safebrowsing", "page"}  # 只用 Safe Browsing 與頁面規則的標記，不用只靠名稱的標記
MIN_SEEDS = 2  # 同一群至少幾個種子，避免單一誤判擴散
MAX_GROUP = 1000  # 群太大代表型態太常見（.com 每天「6 個字母」約 2,000 個）
MAX_PER_DAY = 1500  # 每天新增的擴散候選上限：每個候選要每天重抓 14 天


def shape(domain: str) -> str:
    """'ab12-c.com.tw' → 'com.tw/aa99-a'：字母換 a、數字換 9，長度保留。"""
    label, tld = split_name(domain.lower())
    return f"{tld}/" + re.sub(r"[a-z]", "a", re.sub(r"[0-9]", "9", label))


def seeds(rows: Iterable[Mapping[str, str]]) -> List[str]:
    return [r["domain"] for r in rows if r.get("source") in SEED_SOURCES]


def _groups(domains: Sequence[str], seed_list: Iterable[str], max_group: int) -> List[str]:
    """符合條件的群，種子多的排前面。"""
    sizes, day = Counter(map(shape, domains)), set(domains)
    hits = Counter(shape(d) for d in set(seed_list) if d in day)
    ok = [g for g, n in hits.items() if n >= MIN_SEEDS and sizes[g] <= max_group]
    return sorted(ok, key=lambda g: (-hits[g], g))


def siblings(domains: Sequence[str], seed_list: Iterable[str], exclude: AbstractSet[str],
             max_group: int = MAX_GROUP, limit: int = MAX_PER_DAY) -> List[Tuple[str, str]]:
    """當天新註冊清單中，與種子同群的其他網域 → [(網域, 群)]，最多 limit 筆。"""
    seed_set = set(seed_list)
    rank = {g: i for i, g in enumerate(_groups(domains, seed_set, max_group))}
    picked = sorted((rank[shape(d)], d) for d in set(domains)
                    if shape(d) in rank and d not in exclude and d not in seed_set)
    return [(d, shape(d)) for _, d in picked[:limit]]


def group_count(pairs: Iterable[Tuple[str, str]]) -> int:
    return len({g for _, g in pairs})


def _days(first_seen: str, today: str) -> int:
    return (date.fromisoformat(today) - date.fromisoformat(first_seen)).days


def promoted_note(old_rows: Iterable[Mapping[str, str]], rows: Iterable[Mapping[str, str]], today: str) -> str:
    """今天由擴散候選轉成的標記；Safe Browsing 那幾筆附「列入後幾天」＝候選比 Safe Browsing 早的天數上限。"""
    since: Dict[str, str] = {r["domain"]: r["first_seen"] for r in old_rows if r.get("seed")}
    hits = [r for r in rows if r["domain"] in since]
    sb = sorted(_days(since[r["domain"]], today) for r in hits if r.get("source") == "safebrowsing")
    note = f"擴散候選轉標記 {len(hits)} 筆"
    return note + (f"，其中 Safe Browsing {len(sb)} 筆（列入後 {', '.join(map(str, sb))} 天）" if sb else "")
