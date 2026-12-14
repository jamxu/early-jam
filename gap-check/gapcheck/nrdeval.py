"""評估工具：正樣本切分、門檻曲線、在誤擋率上限內的最佳抓到率。"""
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from gapcheck.rdap import base_domain

Point = Tuple[float, float, float]  # (門檻, 抓到率, 誤擋率)；分數 >= 門檻即標記


def split_positives(rows: Iterable[Tuple[str, str]], test_from: str) -> Tuple[List[str], List[str]]:
    """rows 為 (民國年月, 網域)；轉成主網域、去重，以第一次被列入的月份切分。"""
    first: Dict[str, str] = {}
    for month, host in rows:
        base = base_domain(host.strip().lower())
        if base and base not in first:
            first[base] = month
    train = [b for b, m in first.items() if m < test_from]
    test = [b for b, m in first.items() if m >= test_from]
    return train, test


def curve(pos: Sequence[float], neg: Sequence[float]) -> List[Point]:
    events = sorted([(s, 1) for s in pos] + [(s, 0) for s in neg], key=lambda e: -e[0])
    pts: List[Point] = []
    tp = fp = 0
    for i, (s, is_pos) in enumerate(events):
        tp, fp = tp + is_pos, fp + (1 - is_pos)
        if i + 1 == len(events) or events[i + 1][0] != s:
            pts.append((s, tp / len(pos), fp / len(neg)))
    return pts


def recall_at_fpr(pts: Sequence[Point], max_fpr: float) -> Optional[Point]:
    ok = [p for p in pts if p[2] <= max_fpr]
    return max(ok, key=lambda p: p[1]) if ok else None
