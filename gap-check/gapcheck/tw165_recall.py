"""165 每月回收率：165 當月新收錄的全部網域中，Jam 標記或列為候選的筆數（docs/roadmap.md 批次 B）。

分母是 165 當月全部（2026-12-08 決定）。另列兩個原因數字：出現在新註冊清單（Jam 每天掃描的來源）裡的筆數，
以及名稱分數過門檻的筆數（全部、以及在清單裡的）。新註冊清單只看 165 該月與前一個月的每日檔；
NAS 沒保存檔案時這兩欄記 None，頁面照實寫沒有清單。
"""
import calendar
import re
from datetime import date
from pathlib import Path
from typing import Iterable, List, Mapping, Optional, Set, Tuple

from gapcheck.nrdscore import score, split_name

MONTH = re.compile(r"^\d{4}-\d{2}$")
LOW_FEED_SHARE = 0.1  # 在清單裡的不到一成時，頁面補一句「每日掃描碰不到 165 的目標」


def registrable(host: str) -> str:
    """wshix.suues.top → suues.top；新註冊清單與 Jam 標記都是這一層。"""
    name, suffix = split_name(host)
    return f"{name.split('.')[-1]}.{suffix}" if name else suffix


def _hit(host: str, keys: Set[str]) -> bool:
    return host in keys or registrable(host) in keys


def _lower(names: Iterable[str]) -> Set[str]:
    return {n.strip().lower() for n in names if n.strip()}


def _over(hosts: Iterable[str], model: Mapping[str, float], threshold: float) -> int:
    return sum(score(registrable(h), model) >= threshold for h in hosts)


def recall(listed: Iterable[str], flagged: Iterable[str], candidates: Iterable[str], nrd: Optional[Set[str]],
           model: Mapping[str, float], threshold: float) -> dict:
    """listed：165 當月網域；flagged／candidates：Jam 標記與候選的網域（不分日期）；nrd：清單網域，None＝沒有檔案。"""
    hosts, flags, cands = _lower(listed), _lower(flagged), _lower(candidates)
    hit = {h for h in hosts if _hit(h, flags)}
    in_feed = None if nrd is None else {h for h in hosts if _hit(h, nrd)}
    return {"total": len(hosts), "flagged": len(hit), "candidates": sum(_hit(h, cands) for h in hosts - hit),
            "over": _over(hosts, model, threshold), "nrd": None if in_feed is None else len(in_feed),
            "nrd_over": None if in_feed is None else _over(in_feed, model, threshold)}


def nrd_window(month: str) -> Tuple[str, str]:
    """165 只到月份：當月收錄的網域可能前一個月就註冊，所以看前一個月初到當月底。"""
    y, m = (int(x) for x in month.split("-"))
    py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
    return date(py, pm, 1).isoformat(), date(y, m, calendar.monthrange(y, m)[1]).isoformat()


def wanted_names(listed: Iterable[str]) -> Set[str]:
    """比對清單時只需要的名稱：165 的網域與它們的可註冊網域。"""
    hosts = _lower(listed)
    return hosts | {registrable(h) for h in hosts}


def _read_names(path: Path, wanted: Optional[Set[str]]) -> Set[str]:
    names = _lower(path.read_text(encoding="utf-8").split())
    return names if wanted is None else names & wanted


def load_nrd(nrd_dir: Path, month: str, wanted: Optional[Set[str]] = None) -> Tuple[Optional[Set[str]], List[str]]:
    """(窗內新註冊網域, 有檔案的日期)；給了 wanted 就逐檔只留其中的名稱（兩個月約 400 萬筆，不全放進記憶體）。
    目錄不存在或窗內沒有檔案時回傳 (None, [])。"""
    start, end = nrd_window(month)
    files = sorted(f for f in nrd_dir.glob("????-??-??.txt") if start <= f.stem <= end) if nrd_dir.is_dir() else []
    if not files:
        return None, []
    return set().union(*(_read_names(f, wanted) for f in files)), [f.stem for f in files]


def _month_name(month: str) -> str:
    if not MONTH.match(month):
        raise ValueError(f"165 月份格式不對：{month!r}")
    y, m = month.split("-")
    return f"{calendar.month_name[int(m)]} {y}"


def _feed_text(s: dict) -> str:
    if s["nrd"] is None:
        return "How many were in the new-domain feed JamBrowser scans is not known: no new-domain feed files were kept for that period. "
    return (f'{s["nrd"]:,} were in the new-domain feed JamBrowser scans ({s["nrd_days"]} days available, '
            f'{s["nrd_from"]} to {s["nrd_to"]}), and {s["nrd_over"]:,} of them scored above the name threshold. ')


def _tail(s: dict) -> str:
    if s["nrd"] is None or not s["total"] or s["nrd"] / s["total"] >= LOW_FEED_SHARE:
        return ""
    return (" Most domains 165 blocks are not in the new-domain feed JamBrowser scans; checking pages when people open them, "
            "in the browser extension, is meant to reach them.")


def render_recall_row(s: dict) -> str:
    """第 04 節「Recall against 165」列，自動區 auto:recall-row。"""
    share = f'{s["over"] / s["total"]:.1%}' if s["total"] else "0%"
    status = (f'<span class="pill run">Measured</span> {s["flagged"]:,} of {s["total"]:,} ({_month_name(s["month"])}); '
              f'{s["candidates"]:,} more were JamBrowser candidates. ' + _feed_text(s) +
              f'Scored by name alone, {s["over"]:,} ({share}) of all {s["total"]:,} would pass the threshold.' + _tail(s))
    return ("\n            <tr><td>Recall against 165's newly listed domains</td><td>Reported monthly</td>"
            f"<td>{status}</td></tr>\n            ")
