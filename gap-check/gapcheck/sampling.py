"""批次 L：賭博、色情、違禁品改成抽樣審核（2026-12-26 決定，docs/decisions.md 同日一節）。

詐騙類與其他類型（血腥、惡意程式）一律全部進審核清單；賭博、色情、違禁品每個類型每批抽 10%、至少 5 筆，
用網域與種子（批次日期）的雜湊排序，同樣的輸入每次抽出一樣的結果。
精確率分兩層：全審的一層與抽樣的一層各自計算，合計依兩層的標記數加權，不直接相加。
"""
import hashlib
import math
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from gapcheck.coverage_gap import GAP_TYPES, OTHER_TYPES
from gapcheck.review import flag_key

Row = Mapping[str, str]
SAMPLED_TYPES = OTHER_TYPES
SAMPLE_SHARE = 0.10
SAMPLE_MIN = 5


def is_sampled(risk_type: str) -> bool:
    return risk_type in SAMPLED_TYPES


def sample_size(n: int) -> int:
    """每個類型抽幾筆：10% 無條件進位、至少 5 筆，不超過總數。"""
    return min(n, max(SAMPLE_MIN, math.ceil(n * SAMPLE_SHARE)))


def _rank(seed: str, row: Row) -> str:
    return hashlib.sha256(f"{seed}:{row['domain']}:{row['detected_at']}".encode()).hexdigest()


def _by_type(rows: Iterable[Row]) -> Dict[str, List[Row]]:
    groups: Dict[str, List[Row]] = {}
    for r in rows:
        groups.setdefault(r["risk_type"], []).append(r)
    return groups


def _pick(rows: Sequence[Row], seed: str) -> Tuple[List[Row], List[Row]]:
    ranked = sorted(rows, key=lambda r: _rank(seed, r))
    k = sample_size(len(ranked))
    return ranked[:k], ranked[k:]


def draw(rows: Iterable[Row], seed: str) -> Tuple[List[Row], List[Row]]:
    """(要審的列, 沒抽中的列)：全審類型在前（照輸入順序），抽樣類型依類型名稱排在後面。不改輸入。"""
    rows = list(rows)
    picked = [r for r in rows if not is_sampled(r["risk_type"])]
    skipped: List[Row] = []
    for _, group in sorted(_by_type(r for r in rows if is_sampled(r["risk_type"])).items()):
        took, left = _pick(group, seed)
        picked, skipped = picked + took, skipped + left
    return picked, skipped


def _flag_types(labels: Iterable[Row]) -> Dict[Tuple[str, str], str]:
    return {flag_key(l.get("domain"), l.get("detected_at")): l.get("risk_type", "") for l in labels}


def split_reviews(labels: Iterable[Row], reviews: Iterable[Row]) -> Tuple[List[Row], List[Row]]:
    """(全審層, 抽樣層) 的審核；依標記當時的類型分層（抽樣依標記類型決定），不是審核者修正後的類型。"""
    types = _flag_types(labels)
    known = [(r, types.get((r["domain"], r["detected_at"]))) for r in reviews]
    return ([r for r, t in known if t is not None and not is_sampled(t)],
            [r for r, t in known if t is not None and is_sampled(t)])


def stratum_sizes(labels: Iterable[Row]) -> Tuple[int, int]:
    """(全審層, 抽樣層) 的標記數，合計精確率的權重。"""
    kinds = [is_sampled(l.get("risk_type", "")) for l in labels]
    return kinds.count(False), kinds.count(True)


def scam_confirmed(labels: Iterable[Row], reviews: Iterable[Row]) -> int:
    """審核判 risky、而且修正後（沒修正就是標記時）仍是詐騙類的筆數：「詐騙」口徑（2026-12-22 決定）。"""
    types = _flag_types(labels)
    kinds = [r.get("risk_type") or types.get((r["domain"], r["detected_at"]), "") for r in reviews if r["verdict"] == "risky"]
    return sum(k in GAP_TYPES for k in kinds)


def weighted(full: Mapping, sampled: Mapping, sizes: Tuple[int, int]) -> Optional[float]:
    """兩層精確率依標記數加權；沒有審核的層不算，兩層都沒有時回 None。"""
    parts = [(size, s["precision"]) for s, size in zip((full, sampled), sizes) if s["n"] and size]
    total = sum(size for size, _ in parts)
    return sum(size * p for size, p in parts) / total if total else None
