"""曝光點取樣第 2 步：取樣後每天重查到網站下線（docs/roadmap.md 批次 B）。

取樣隔天起 MAX_AGE 天內每天查：取樣當下還沒警告的 Safe Browsing（原始連結）與 ISP DNS，記下第一次警告的日期；
網站是否還連得上也每天查。連續 liveness.OFFLINE_DAYS 天（每天都有查到）連不上算下線，之後只查是否又連得上（又連得上就恢復完整重查）。

事件（out/exposure/events.csv，欄位 EVENT_FIELDS，一個網站每種來源最多一列）：
- safebrowsing／isp：at＝第一次查到警告的日期，evidence＝威脅類型或 isp_blocked；之後不再改寫
- down：目前連不上的這一段，at＝第一天、evidence＝最近一次查到連不上的日期；連得上時刪除
- jam：tools/exposure-sync.mjs 推送時從 targets 補（取樣時未列入、之後才列入的日期），這裡原樣保留
"""
from typing import AbstractSet, Dict, List, Mapping, Optional, Sequence, Tuple

from gapcheck import liveness

EVENT_FIELDS = ["host", "source", "at", "evidence"]
MAX_AGE = 60
DOWN = "down"
Row = Mapping[str, str]
Index = Dict[Tuple[str, str], Row]


def due(samples: Sequence[Row], today: str) -> List[Row]:
    """取樣隔天起 MAX_AGE 天內的樣本。"""
    return [s for s in samples if 0 < liveness.days_between(s["sampled_at"], today) <= MAX_AGE]


def index(events: Sequence[Row]) -> Index:
    return {(e["host"], e["source"]): e for e in events}


def is_offline(down: Optional[Row]) -> bool:
    """連續 liveness.OFFLINE_DAYS 天（含頭尾）都連不上。"""
    return bool(down) and liveness.is_offline(down["at"], down["evidence"])


def missing(sample: Row, idx: Index) -> set:
    """還沒警告過的來源：取樣當下沒警告、之後也還沒記到事件。"""
    warned = {"safebrowsing": bool(sample.get("sb")), "isp": sample.get("dns") == "isp_blocked"}
    return {src for src, hit in warned.items() if not hit and (sample["host"], src) not in idx}


def plan(todo: Sequence[Row], idx: Index) -> Tuple[List[Row], List[Row], List[Row]]:
    """(要查 Safe Browsing 的, 要查 ISP DNS 的, 要查是否連得上的)；已下線的只查是否連得上。"""
    online = [s for s in todo if not is_offline(idx.get((s["host"], DOWN)))]
    return ([s for s in online if "safebrowsing" in missing(s, idx)],
            [s for s in online if "isp" in missing(s, idx)], list(todo))


def _event(host: str, source: str, at: str, evidence: str) -> Dict[str, str]:
    return dict(zip(EVENT_FIELDS, [host, source, at, evidence]))


def _host_events(host: str, idx: Index, threats: Mapping[str, AbstractSet[str]], isp: AbstractSet[str],
                 up: Optional[bool], today: str) -> List[Dict[str, str]]:
    rows = []
    if threats.get(host) and (host, "safebrowsing") not in idx:
        rows.append(_event(host, "safebrowsing", today, "|".join(sorted(threats[host]))))
    if host in isp and (host, "isp") not in idx:
        rows.append(_event(host, "isp", today, "isp_blocked"))
    if up is False:
        prev = idx.get((host, DOWN))
        start = liveness.streak_start(prev["at"], prev["evidence"], today) if prev else today
        rows.append(_event(host, DOWN, start, today))
    return rows


def update(events: Sequence[Row], todo: Sequence[Row], threats: Mapping[str, AbstractSet[str]],
           isp: AbstractSet[str], alive: Mapping[str, bool], today: str) -> List[Dict[str, str]]:
    """全部事件：今天查過連線的網站，down 依今天結果重算；其他列原樣保留，新事件接在後面。"""
    idx = index(events)
    kept = [dict(e) for e in events if not (e["source"] == DOWN and e["host"] in alive)]
    new = [r for h in sorted({s["host"] for s in todo})
           for r in _host_events(h, idx, threats, isp, alive.get(h), today)]
    return kept + new


def summary(checked: int, before: Sequence[Row], after: Sequence[Row]) -> str:
    old = {(e["host"], e["source"]) for e in before if e["source"] != DOWN}
    fresh = [e for e in after if e["source"] != DOWN and (e["host"], e["source"]) not in old]
    count = lambda src: sum(e["source"] == src for e in fresh)
    offline = sum(e["source"] == DOWN and is_offline(e) for e in after)
    return f"曝光點重查 {checked} 筆：新警告 Safe Browsing {count('safebrowsing')}、ISP {count('isp')}；已下線 {offline} 筆"
