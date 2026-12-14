"""涵蓋缺口：Jam 標記時還沒公開、人工確認有風險，而且標記後 30／60 天 Safe Browsing 與 ISP DNS 仍沒擋的詐騙標記。

「之後被收錄」等不到時，用這個指標證明 Jam 補到別人涵蓋不到之處（docs/roadmap.md 批次 B）。
只計釣魚、詐騙、假購物、不實廣告；賭博與色情 ISP 本來就不擋，另列不計（2026-12-05 決定）。
類型以人工審核修正後為準（review.retyped）；電子煙等違禁品 illegal_goods 警告正確但不是詐騙，也另列不計（2026-12-14 決定）。
"""
from datetime import date, timedelta
from typing import Dict, Iterable, List, Mapping, Set, Tuple

from gapcheck.review import flag_key, retyped

Row = Mapping[str, str]
GAP_TYPES = ("phishing", "fraud", "shop_scam", "false_ad")
OTHER_TYPES = ("gambling", "adult", "illegal_goods")
BLOCKERS = ("safebrowsing", "isp")  # 只看這兩者有沒有擋；165 等名單是領先時間的對照，不是封鎖
GAP_TARGET = 30
WINDOWS = (30, 60)


def _day(s: str) -> date:
    return date.fromisoformat(s[:10])


def _blocked_on(events: Iterable[Row]) -> Dict[str, date]:
    """網域 → Safe Browsing 或 ISP DNS 最早擋下的日期。"""
    out: Dict[str, date] = {}
    for e in events:
        if e["source"] in BLOCKERS and e.get("public_at"):
            d, key = _day(e["public_at"]), e["domain"].strip().lower()
            out[key] = min(d, out.get(key, d))
    return out


def _risky_keys(reviews: Iterable[Row]) -> Tuple[Set[Tuple[str, str]], Set[Tuple[str, str]]]:
    """(人工判定 risky 的鍵, 所有審過的鍵)；鍵是 (網域, 標記日)。"""
    keys = [(flag_key(r["domain"], r["detected_at"]), r["verdict"]) for r in reviews]
    return {k for k, v in keys if v == "risky"}, {k for k, _ in keys}


def _normalised(labels: Iterable[Row]) -> List[Dict[str, str]]:
    """網域小寫、網域與標記日去空白，和審核、事件用同一種鍵（新列，不改輸入）。"""
    return [{**r, **dict(zip(("domain", "detected_at"), flag_key(r["domain"], r["detected_at"])))}
            for r in labels]


def _open_flags(labels: Iterable[Row], since: str, kinds: Tuple[str, ...]) -> List[Row]:
    return [r for r in labels if r["detected_at"] >= since and r["public_at_detection"] != "true"
            and r["risk_type"] in kinds]


def _unblocked(flag: Row, blocked: Dict[str, date], days: int) -> bool:
    """標記後 days 天內 Safe Browsing 與 ISP DNS 都沒擋。"""
    at = blocked.get(flag["domain"].strip().lower())
    return at is None or at > _day(flag["detected_at"]) + timedelta(days=days)


def _old_enough(flag: Row, as_of: date, days: int) -> bool:
    return as_of >= _day(flag["detected_at"]) + timedelta(days=days)


def coverage_gap(labels: Iterable[Row], events: Iterable[Row], reviews: Iterable[Row],
                 as_of: str, since: str) -> dict:
    """{"d30", "d60": 滿期仍沒被擋的確認標記, "young": 還沒滿 30 天, "blocked": 30 天內被擋,
    "unreviewed": 還沒人工判定, "other": 尚未公開的賭博與色情標記（不計）}。"""
    reviews = list(reviews)
    labels, today, blocked = _normalised(retyped(labels, reviews)), _day(as_of), _blocked_on(events)
    risky, reviewed = _risky_keys(reviews)
    flags = _open_flags(labels, since, GAP_TYPES)
    confirmed = [f for f in flags if (f["domain"], f["detected_at"]) in risky]
    mature = [f for f in confirmed if _old_enough(f, today, WINDOWS[0])]
    counts = {f"d{n}": sum(_old_enough(f, today, n) and _unblocked(f, blocked, n) for f in confirmed)
              for n in WINDOWS}
    return {**counts, "young": len(confirmed) - len(mature),
            "blocked": sum(not _unblocked(f, blocked, WINDOWS[0]) for f in mature),
            "unreviewed": sum((f["domain"], f["detected_at"]) not in reviewed for f in flags),
            "other": len(_open_flags(labels, since, OTHER_TYPES))}


def _gap_status(g: Mapping[str, int]) -> str:
    met = g["d30"] >= GAP_TARGET
    pill = '<span class="pill run">Met</span>' if met else '<span class="pill run">Collecting</span>'
    notes = [f'{g["young"]} more not yet 30 days old' if g["young"] else "",
             f'{g["blocked"]} later blocked' if g["blocked"] else "",
             f'{g["unreviewed"]} waiting for review' if g["unreviewed"] else "",
             f'{g["other"]} gambling, adult and illegal-goods flags not counted' if g["other"] else ""]
    tail = "; ".join(n for n in notes if n)
    return f'{pill} {g["d30"]} so far ({g["d60"]} still unblocked at 60 days)' + (f"; {tail}" if tail else "")


def render_gap_row(g: Mapping[str, int]) -> str:
    """第 04 節的涵蓋缺口列：釣魚、詐騙、假購物、不實廣告，人工確認、30 天後 Safe Browsing 與 ISP DNS 仍沒擋。"""
    return ("\n            <tr><td>Confirmed scam flags still unblocked 30 days later "
            "(phishing, fraud, scam shops, false ads; not blocked by Safe Browsing or Taiwan ISP DNS)</td>"
            f"<td>≥ {GAP_TARGET}</td><td>{_gap_status(g)}</td></tr>\n            ")
