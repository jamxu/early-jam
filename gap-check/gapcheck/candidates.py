"""名稱分數過門檻、但首頁還沒有證據的網域：列為候選，之後每日重抓，出現證據才標記。"""
from datetime import date
from typing import AbstractSet, Callable, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Tuple, TypeVar

T = TypeVar("T")

CANDIDATE_FIELDS = ["domain", "score", "first_seen", "seed"]  # seed：同批擴散的群（campaign.shape），一般候選留空


def _age(first_seen: str, today: str) -> int:
    return (date.fromisoformat(today) - date.fromisoformat(first_seen)).days


def pending(rows: Iterable[Mapping[str, str]], labeled: AbstractSet[str], today: str,
            max_age: int) -> Dict[str, Tuple[str, float]]:
    """網域 → (列為候選的日期, 分數)；只看 1～max_age 天前列入、尚未標記者。"""
    return {r["domain"]: (r["first_seen"], float(r["score"])) for r in rows
            if r["domain"] not in labeled and 0 < _age(r["first_seen"], today) <= max_age}


def new_rows(cands: Iterable[Tuple[str, float]], today: str,
             seeds: Optional[Mapping[str, str]] = None) -> List[Dict[str, str]]:
    groups = seeds or {}
    return [dict(zip(CANDIDATE_FIELDS, [d, f"{s:.2f}", today, groups.get(d, "")])) for d, s in cands]


def newest_first(old: Mapping[str, Tuple[str, float]]) -> List[Tuple[str, float]]:
    """舊候選依列入日由新到舊（同日依網域）：多數候選在列入後 1～2 天轉標記，時間不夠時先抓新的。"""
    ordered = sorted(old.items(), key=lambda kv: kv[0])
    return [(d, s) for d, (_, s) in sorted(ordered, key=lambda kv: kv[1][0], reverse=True)]


def batches_until(items: Sequence[T], size: int, clock: Callable[[], float], deadline: float) -> Iterator[List[T]]:
    """每批 size 筆；每批開始前看 clock()，過了 deadline 就不再開始新的一批。"""
    for i in range(0, len(items), size):
        if clock() >= deadline:
            return
        yield list(items[i:i + size])
