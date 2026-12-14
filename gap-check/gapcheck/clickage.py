"""實驗 A：正常熱門網站中「新網域」的比例（純函式）。"""
from __future__ import annotations

import random
from collections import Counter
from datetime import date
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

Ranked = Tuple[int, str]
Stratum = Tuple[str, int, int, int]  # (標籤, 最低排名, 最高排名, 抽樣數)
Sampled = Tuple[int, str, str]  # (排名, 網域, 層標籤)
THRESHOLDS = (30, 60, 90, 365)


def stratified_sample(ranked: Sequence[Ranked], strata: Sequence[Stratum], seed: int) -> List[Sampled]:
    """依排名分層抽樣；同一 seed 結果固定，依排名排序。"""
    rng, out = random.Random(seed), []
    for label, lo, hi, n in strata:
        pool = [(r, d) for r, d in ranked if lo <= r <= hi]
        out += [(r, d, label) for r, d in rng.sample(pool, min(n, len(pool)))]
    return sorted(out)


def age_days(registered: date, today: date) -> int:
    return (today - registered).days


def age_shares(ages: Sequence[int], thresholds: Iterable[int] = THRESHOLDS) -> Dict[int, Optional[float]]:
    """網域年齡「未滿」各門檻天數的比例。"""
    return {t: (sum(a < t for a in ages) / len(ages) if ages else None) for t in thresholds}


def no_rdap_tlds(rows: Iterable[Tuple[str, str]]) -> List[Tuple[str, int]]:
    """rdap.org 回 404（該頂級網域沒有 RDAP 服務）的頂級網域及次數，多到少。"""
    return Counter(d.rsplit(".", 1)[-1] for d, status in rows if status == "error 404").most_common()
