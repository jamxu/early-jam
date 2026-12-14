"""CT 新網域候選（tools/ct-watch.mjs 每日 CSV）併入每日新註冊清單，讓同一網域比 NRD 清單早約 2 天進候選流程。

ct-watch 已用名稱分數篩過、並丟掉註冊超過 30 天的續發憑證；這裡再擋一次舊網域，
查不到註冊日的（約 26%）只排除 165 已收錄的，避免把 165 早就收錄的舊網域當成新網域。
標記仍走 daily_watch 原流程：要有網站證據才標記，沒有就列候選。
"""
import csv
from datetime import date
from pathlib import Path
from typing import AbstractSet, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Set, Tuple

CT_MAX_AGE = 30  # 天；與 tools/ct-watch.mjs MAX_AGE_DAYS 相同
CT_DAILY_MAX = 3000  # 每日最多併入筆數；試跑每天約 480 個網域


def _rows(path: Path) -> Iterator[Mapping[str, str]]:
    try:
        # ct-watch 可能正在寫今天的檔案：最後一行可能只寫一半，截斷的 UTF-8 用替代字元，不放棄整檔
        with path.open(encoding="utf-8", errors="replace", newline="") as f:
            yield from csv.DictReader(f)
    except (OSError, csv.Error):
        return


def _young(registered: str, today: str) -> bool:
    try:
        return (date.fromisoformat(today) - date.fromisoformat(registered)).days <= CT_MAX_AGE
    except ValueError:
        return False


def _keep(row: Mapping[str, str], stopped: AbstractSet[str], today: str) -> bool:
    registered = (row.get("registered") or "").strip()
    domain = (row.get("domain") or "").strip().lower()
    return _young(registered, today) if registered else domain not in stopped


def _domains(rows: Iterable[Mapping[str, str]], stopped: AbstractSet[str], today: str) -> Iterator[str]:
    for r in rows:
        domain = (r.get("domain") or "").strip().lower()
        if domain and "." in domain and _keep(r, stopped, today):
            yield domain


def ct_domains(ct_dir: Optional[Path], days: Sequence[str], stopped: AbstractSet[str], today: str) -> List[str]:
    """依日期順序讀 <ct_dir>/<day>.csv，回傳去重後的網域；資料夾或檔案不存在就是空清單。"""
    if ct_dir is None or not ct_dir.is_dir():
        return []
    out: Dict[str, None] = {}
    for day in days:
        for d in _domains(_rows(ct_dir / f"{day}.csv"), stopped, today):
            out.setdefault(d, None)
            if len(out) >= CT_DAILY_MAX:
                return list(out)
    return list(out)


def merge(nrd: Sequence[str], ct: Sequence[str]) -> Tuple[List[str], Set[str]]:
    """NRD 清單加上不在其中的 CT 網域；第二個值是只從 CT 來的網域。"""
    known = set(nrd)
    only_ct = [d for d in ct if d not in known]
    return list(nrd) + only_ct, set(only_ct)
