"""依詐騙類型各自對照最該收錄它的名單，量 Jam 是否比那份名單早。

釣魚對照 Safe Browsing 與釣魚名單、詐騙與假購物對照 165、賭博與色情對照 ISP DNS；其他類型沒有對應名單，不比較。
標記當下（evidence 的 sb=／stopped=／dns=）或標記當天以前已收錄算「已在名單上」，之後才收錄才算 Jam 較早。純函式，不讀檔。
"""
import html
import statistics
from datetime import date
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

from gapcheck.leadstats import first_rows

Row = Mapping[str, str]

# (類型名稱, risk_type, 對照名單名稱, 標記當下的 evidence 判斷, 之後收錄的來源代號)
GROUPS: Tuple[Tuple[str, Tuple[str, ...], str, Tuple[str, ...], Tuple[str, ...]], ...] = (
    ("Phishing", ("phishing",), "Safe Browsing and phishing lists", ("sb",),
     ("safebrowsing", "cert-pl", "phishing-database", "destroylist")),
    ("Fraud and scam shops", ("fraud", "shop_scam"), "Taiwan 165", ("stopped",), ("tw165", "tw165-invest")),
    ("Gambling and adult", ("gambling", "adult"), "Taiwan ISP DNS", ("isp",), ("isp",)),
)
_AT_DETECTION = {"sb": lambda ev: "sb=" in ev and "sb=none" not in ev,
                 "stopped": lambda ev: "stopped=yes" in ev,
                 "isp": lambda ev: "dns=isp_blocked" in ev}


def _listed_at_detection(r: Row, checks: Iterable[str]) -> bool:
    return any(_AT_DETECTION[c](r.get("evidence", "")) for c in checks)


def _public_dates(events: Iterable[Row], listed: Iterable[Row]) -> List[Tuple[str, str, str]]:
    """(網域, 來源, 公開日)：ISP／Safe Browsing 重查事件加上外部名單收錄。"""
    return [(e["domain"], e["source"], e["public_at"]) for e in events] + \
        [(r["domain"], r["source"], r["listed"]) for r in listed]


def _first_listing(dates: Iterable[Tuple[str, str, str]], domain: str, sources: Iterable[str]) -> Optional[str]:
    days = [day for d, s, day in dates if d == domain and s in sources]
    return min(days) if days else None


def _lead(r: Row, checks, sources, dates) -> Optional[int]:
    """標記到對照名單收錄的天數；標記當下已收錄回 0，還沒收錄回 None。"""
    if _listed_at_detection(r, checks):
        return 0
    day = _first_listing(dates, r["domain"], sources)
    return None if day is None else (date.fromisoformat(day) - date.fromisoformat(r["detected_at"])).days


def _latest(sources: Iterable[str], latest: Mapping[str, str]) -> Optional[str]:
    """對照名單目前收錄到哪一天；ISP DNS 是即時查詢，沒有這個日期。"""
    days = [latest[src] for src in sources if src in latest]
    return max(days) if days else None


def _group(name, kinds, comparator, checks, sources, rows, dates, latest) -> Dict:
    mine = [r for r in rows if r["risk_type"] in kinds]
    leads = [_lead(r, checks, sources, dates) for r in mine]
    unlisted = [r["detected_at"] for r, x in zip(mine, leads) if x is None]
    reach = _latest(sources, latest)
    return {"type": name, "comparator": comparator, "flags": len(leads),
            "before": sum(x is not None and x <= 0 for x in leads),
            "later": sorted(x for x in leads if x is not None and x > 0),
            "unlisted": len(unlisted), "latest": reach,
            "waiting": bool(unlisted) and reach is not None and reach < min(unlisted)}


def compare(labels: Iterable[Row], events: Iterable[Row], listed: Iterable[Row],
            latest: Optional[Mapping[str, str]] = None) -> List[Dict]:
    """每類一筆：flags 標記數、before 已在名單上、later Jam 較早時的領先天數、unlisted 名單還沒收錄、
    latest 對照名單收錄到哪天、waiting 名單還沒更新到 Jam 標記的日期（例如 165 每月才公布）。
    waiting 指「名單日期早於最早一筆未收錄的標記」：165 只到月份，10 月下旬的標記要等 11 月名單公布才算比過；
    只要有一筆未收錄的標記早於名單日期（名單已涵蓋卻沒收），就不算等待。"""
    rows, dates = list(first_rows(labels).values()), _public_dates(events, listed)
    return [_group(*g, rows, dates, latest or {}) for g in GROUPS]


def month_name(day: str) -> str:
    """"2026-10-01" → "October 2026"。"""
    return date.fromisoformat(day).strftime("%B %Y")


def _median_text(g: Dict) -> str:
    if g["waiting"] and not g["later"] and not g["before"]:
        return f'waiting for the next list (latest covers {month_name(g["latest"])})'
    if g["later"]:
        return f'{statistics.median(g["later"]):g} days'
    return "no listing yet" if not g["before"] else "JamBrowser was not earlier"


def _row(g: Dict) -> str:
    compared = g["before"] + len(g["later"])
    return (f'            <tr><td>{html.escape(g["type"])}</td><td>{html.escape(g["comparator"])}</td>'
            f'<td class="num">{g["flags"]}</td><td class="num">{len(g["later"])} of {compared}</td>'
            f'<td class="num">{g["unlisted"]}</td><td>{_median_text(g)}</td></tr>\n')


def render_type_rows(groups: List[Dict]) -> str:
    """第 04 節依類型對照表的內容列。"""
    return "\n" + "".join(_row(g) for g in groups) + "            "
