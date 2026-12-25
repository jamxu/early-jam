"""在線且未被擋的天數：人工確認有風險的詐騙標記，從標記日起網站仍在線、Safe Browsing 與 ISP DNS 都沒擋的天數。

這段時間只有 Jam 在警告；網站兩天就下線、從沒被擋時，涵蓋缺口指標（coverage_gap）算不到，這裡算得到
（docs/roadmap.md 批次 B）。天數＝標記日到最早的（Safe Browsing 或 ISP 擋、下線、第 MAX_AGE 天）。
下線日是連續 OFFLINE_DAYS 天連不上那一段的第一天（gapcheck/watch_liveness.py 每天記錄）。
不回溯：第一次在線檢查比標記日晚超過 START_GRACE 天的標記算無法量測；同網域再次被標記、檢查早於標記日的也算無法量測。
進行中的窗口只算到最後一次檢查的日期（排程停擺的日子沒有人看到，不算）。不列入 Phase 0 判定（2026-12-11 使用者決定）。
"""
import statistics
from datetime import date, timedelta
from typing import Dict, Iterable, Mapping, Optional

from gapcheck import liveness
from gapcheck.coverage_gap import GAP_TARGET, GAP_TYPES, _blocked_on, _normalised, _open_flags, _risky_keys
from gapcheck.review import retyped
from gapcheck.watch_liveness import CHECKED, DOWN, MAX_AGE, index

Row = Mapping[str, str]
START_GRACE = 2  # 標記隔天起查；容許漏跑一天


def _day(s: str) -> date:
    return date.fromisoformat(s[:10])


def _measurable(flag: Row, idx: Mapping) -> bool:
    first = idx.get((flag["domain"], CHECKED))
    return bool(first) and 0 <= (_day(first["at"]) - _day(flag["detected_at"])).days <= START_GRACE


def _end(flag: Row, idx: Mapping, blocked: Mapping[str, date]) -> date:
    """窗口結束日：被擋、下線、第 MAX_AGE 天中最早的。"""
    ends = [_day(flag["detected_at"]) + timedelta(days=MAX_AGE)]
    if flag["domain"] in blocked:
        ends.append(blocked[flag["domain"]])
    down = idx.get((flag["domain"], DOWN))
    if down and liveness.is_offline(down["at"], down["evidence"]):
        ends.append(_day(down["at"]))
    return min(ends)


def _window(flag: Row, idx: Mapping, blocked: Mapping[str, date], today: date) -> Dict[str, object]:
    end, last = _end(flag, idx, blocked), _day(idx[(flag["domain"], CHECKED)]["evidence"])
    return {"done": end <= today, "days": ((end if end <= today else min(today, last)) - _day(flag["detected_at"])).days}


def unblocked_days(labels: Iterable[Row], events: Iterable[Row], rows: Iterable[Row], reviews: Iterable[Row],
                   as_of: str, since: str) -> Dict[str, Optional[int]]:
    """{"confirmed", "finished", "open", "median"（已結束者）, "total"（含進行中至今）, "unreviewed", "unmeasured"}。"""
    reviews = list(reviews)
    flags = _open_flags(_normalised(retyped(labels, reviews)), since, GAP_TYPES)
    idx, blocked = index(rows), _blocked_on(events)
    risky, reviewed = _risky_keys(reviews)
    measured = [f for f in flags if _measurable(f, idx)]
    windows = [_window(f, idx, blocked, _day(as_of)) for f in measured if (f["domain"], f["detected_at"]) in risky]
    done = [w["days"] for w in windows if w["done"]]
    return {"confirmed": len(windows), "finished": len(done), "open": len(windows) - len(done),
            "median": round(statistics.median(done)) if done else None, "total": sum(w["days"] for w in windows),
            "unreviewed": sum((f["domain"], f["detected_at"]) not in reviewed for f in measured),
            "unmeasured": len(flags) - len(measured)}


def _status(s: Mapping[str, Optional[int]]) -> str:
    pill = "Measured" if s["finished"] >= GAP_TARGET else "Collecting"
    head = (f'median {s["median"]} days over {s["finished"]} finished' if s["finished"]
            else "no confirmed flag has finished yet")
    notes = [f'{s["total"]} days in all across {s["confirmed"]} confirmed flags',
             f'{s["open"]} still being watched' if s["open"] else "",
             f'{s["unreviewed"]} waiting for review' if s["unreviewed"] else "",
             f'{s["unmeasured"]} flagged before daily checks began, not measured' if s["unmeasured"] else ""]
    return f'<span class="pill run">{pill}</span> {head}; ' + "; ".join(n for n in notes if n) + "."


def render_unblocked_row(s: Mapping[str, Optional[int]]) -> str:
    """第 04 節的在線未被擋天數列（Tracked，不列入 Phase 0 判定）。"""
    return ("\n            <tr><td>Days a confirmed scam site stayed online while neither Safe Browsing nor Taiwan ISP DNS "
            "blocked it, so only JamBrowser warned (phishing, fraud, scam shops, false ads; from the flag date until a block, "
            f"the site going offline for {liveness.OFFLINE_DAYS} days in a row, or {MAX_AGE} days)</td>"
            f"<td>Tracked, not part of the Phase 0 decision</td><td>{_status(s)}</td></tr>\n            ")
