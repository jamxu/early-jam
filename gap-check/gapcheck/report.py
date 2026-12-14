"""彙整檢查結果：Safe Browsing 覆蓋率、ISP 封鎖率，以及兩者都沒擋住的缺口。"""
from __future__ import annotations

from collections import Counter
from typing import Dict, List, NamedTuple, Optional

REACHABLE_ISP = {"live", "isp_differs"}
RESOLVES_PUBLIC = {"live", "isp_differs", "isp_blocked"}


class Row(NamedTuple):
    host: str
    month: str
    category: str
    dns: str
    sb_flagged: Optional[bool]  # None 表示未查 Safe Browsing
    isp_ips: str
    public_ips: str


def _count(rows: List[Row], pred) -> int:
    return sum(1 for r in rows if pred(r))


def summarize(rows: List[Row]) -> Dict:
    has_sb = all(r.sb_flagged is not None for r in rows)
    return {
        "total": len(rows),
        "dns": dict(Counter(r.dns for r in rows)),
        "reachable_public": _count(rows, lambda r: r.dns in RESOLVES_PUBLIC),
        "reachable_isp": _count(rows, lambda r: r.dns in REACHABLE_ISP),
        "sb_flagged": _count(rows, lambda r: r.sb_flagged) if has_sb else None,
        "gap": _count(rows, lambda r: r.dns in REACHABLE_ISP and not r.sb_flagged) if has_sb else None,
    }


def _line(label: str, n: Optional[int], total: int) -> str:
    if n is None:
        return f"{label}：未查詢"
    return f"{label}：{n:,}（{n / total:.1%}）" if total else f"{label}：0"


def format_summary(s: Dict) -> str:
    t = s["total"]
    lines = [f"樣本網域：{t:,}"]
    lines += [_line(f"  DNS {k}", v, t) for k, v in sorted(s["dns"].items())]
    lines.append(_line("公共 DNS 仍可解析（改用 8.8.8.8/DoH 就能連）", s["reachable_public"], t))
    lines.append(_line("ISP DNS 仍可解析（政府封鎖沒生效）", s["reachable_isp"], t))
    lines.append(_line("Safe Browsing 已標記", s["sb_flagged"], t))
    lines.append(_line("缺口：ISP 可連且 Safe Browsing 未標記", s["gap"], t))
    return "\n".join(lines)
