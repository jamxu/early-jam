"""每月評估：165 新列入者中，事前已被每日偵測標記、且當時尚未公開的比例與提前天數。"""
import random
from collections import Counter
from datetime import date
from typing import AbstractSet, Dict, Iterable, List, Mapping, Tuple

from gapcheck.rdap import base_domain, lag_range
from gapcheck.sources import roc_month_to_iso

LabelRow = Mapping[str, str]


def first_listed(rows: Iterable[Tuple[str, str]]) -> Dict[str, str]:
    """rows 為 (民國年月, 網域)；回傳 主網域 → 第一次列入的民國年月。"""
    first: Dict[str, str] = {}
    for month, host in rows:
        base = base_domain(host.strip().lower())
        if base and (base not in first or month < first[base]):
            first[base] = month
    return first


def listed_in(first: Mapping[str, str], roc_month: str) -> Dict[str, str]:
    """該月第一次列入的主網域 → ISO 年月。"""
    return {b: roc_month_to_iso(m) for b, m in first.items() if m == roc_month}


def _lead(month: str, row: LabelRow) -> Tuple[int, int]:
    return lag_range(month, date.fromisoformat(row["detected_at"]))


def recall(listed: Mapping[str, str], seen: AbstractSet[str], labels: Mapping[str, LabelRow]) -> Dict:
    """分母只算出現在每日 NRD 清單中的（有機會被看到的）；被標記時已公開的不算抓到。"""
    pool = [b for b in listed if b in seen]
    caught = [b for b in pool if b in labels]
    private = [b for b in caught if labels[b]["public_at_detection"] == "false"]
    return {"seen": len(pool), "caught": len(caught), "caught_private": len(private),
            "recall": len(private) / len(pool) if pool else 0.0,
            "leads": [_lead(listed[b], labels[b]) for b in private]}


def type_counts(rows: Iterable[LabelRow]) -> Dict[str, int]:
    return dict(Counter(r["risk_type"] for r in rows))


def review_sample(rows: List[LabelRow], listed: AbstractSet[str], n: int, seed: int) -> List[LabelRow]:
    pool = [r for r in rows if r["domain"] not in listed]
    return random.Random(seed).sample(pool, n) if len(pool) > n else pool
