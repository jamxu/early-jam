"""標記在線檢查：詐騙類標記在標記後 1～MAX_AGE 天每天查網站是否還在線（docs/roadmap.md 批次 B「在線且未被擋的天數」）。

只查標記時尚未公開的釣魚、詐騙、假購物、不實廣告（同 coverage_gap.GAP_TYPES）；Safe Browsing 或 ISP DNS 擋下、
或已下線（liveness.OFFLINE_DAYS 天連不上）之後不再查，天數到那天為止（gapcheck/unblocked.py）。

紀錄（out/watch/liveness.csv，欄位 FIELDS，一個網域每種來源最多一列）：
- checked：at＝第一次檢查的日期，evidence＝最近一次檢查的日期（第一次檢查太晚的標記算無法量測）
- down：目前連不上的這一段，at＝第一天、evidence＝最近一次查到連不上的日期；連得上時刪除
不寫進 public_events.csv：那裡的每一列都會被當成「已公開」算進領先時間。
"""
from typing import Dict, Iterable, List, Mapping, Sequence, Set, Tuple

from gapcheck import liveness
from gapcheck.coverage_gap import BLOCKERS, GAP_TYPES

FIELDS = ["domain", "source", "at", "evidence"]
CHECKED, DOWN = "checked", "down"
MAX_AGE = 60
OUTAGE_MIN = 5  # 一次查這麼多筆以上卻全部連不上，多半是我們自己斷線
Row = Mapping[str, str]
Index = Dict[Tuple[str, str], Row]


def _key(domain: str) -> str:
    return domain.strip().lower()


def index(rows: Iterable[Row]) -> Index:
    return {(_key(r["domain"]), r["source"]): r for r in rows}


def offline(idx: Index, domain: str) -> bool:
    down = idx.get((_key(domain), DOWN))
    return bool(down) and liveness.is_offline(down["at"], down["evidence"])


def blocked(events: Iterable[Row]) -> Set[str]:
    """Safe Browsing 或 ISP DNS 擋過的網域（165 等名單不算封鎖）。"""
    return {_key(e["domain"]) for e in events if e["source"] in BLOCKERS}


def _open(flag: Row, today: str) -> bool:
    return (flag["risk_type"] in GAP_TYPES and flag["public_at_detection"] != "true"
            and 0 < liveness.days_between(flag["detected_at"][:10], today) <= MAX_AGE)


def due(labels: Iterable[Row], events: Iterable[Row], rows: Iterable[Row], today: str) -> List[str]:
    """今天要查的網域：還在 MAX_AGE 天內、沒被擋、沒下線的詐騙類標記。"""
    stop, idx = blocked(events), index(rows)
    return sorted({_key(f["domain"]) for f in labels if _open(f, today)
                   if _key(f["domain"]) not in stop and not offline(idx, f["domain"])})


def unchecked_blocked(labels: Iterable[Row], events: Iterable[Row], rows: Iterable[Row], today: str) -> List[str]:
    """還在 MAX_AGE 天內、已被擋、卻還沒有檢查紀錄的網域（標記隔天就被擋的最短窗口，不能算成無法量測）。"""
    stop, idx = blocked(events), index(rows)
    return sorted({_key(f["domain"]) for f in labels if _open(f, today)
                   if _key(f["domain"]) in stop and (_key(f["domain"]), CHECKED) not in idx})


def mark_checked(rows: Sequence[Row], domains: Iterable[str], today: str) -> List[Dict[str, str]]:
    """不連線，只記今天檢查過（已被擋的網站不必再查是否在線）。"""
    return [dict(r) for r in rows] + [_row(d, CHECKED, today, today) for d in domains]


def looks_like_outage(alive: Mapping[str, bool]) -> bool:
    return len(alive) >= OUTAGE_MIN and not any(alive.values())


def _row(domain: str, source: str, at: str, evidence: str) -> Dict[str, str]:
    return dict(zip(FIELDS, [domain, source, at, evidence]))


def _checked_rows(domain: str, up: bool, idx: Index, today: str) -> List[Dict[str, str]]:
    first = idx.get((domain, CHECKED), {}).get("at") or today
    rows = [_row(domain, CHECKED, first, today)]
    if not up:
        prev = idx.get((domain, DOWN), {})
        rows.append(_row(domain, DOWN, liveness.streak_start(prev.get("at", ""), prev.get("evidence", ""), today), today))
    return rows


def update(rows: Sequence[Row], alive: Mapping[str, bool], today: str) -> List[Dict[str, str]]:
    """全部紀錄：今天查過的網域依結果重寫，其他列原樣保留在前面。"""
    idx = index(rows)
    kept = [dict(r) for r in rows if _key(r["domain"]) not in alive]
    return kept + [r for d in sorted(alive) for r in _checked_rows(d, alive[d], idx, today)]


def summary(checked: int, rows: Iterable[Row]) -> str:
    down = [r for r in rows if r["source"] == DOWN]
    gone = sum(liveness.is_offline(r["at"], r["evidence"]) for r in down)
    return f"標記在線檢查 {checked} 筆：連不上 {len(down)} 筆，其中已下線 {gone} 筆"
