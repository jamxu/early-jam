"""曝光點取樣第 3 步：/progress 第 04 節的曝光點取樣列（自動區 auto:exposure-row）。

民眾轉傳給 Cofacts 的非熱門網址，取樣當下與之後 Safe Browsing、台灣 ISP DNS、Jam 各自警告了幾筆，
依 Cofacts 是否標為詐騙分開；尚未人工確認。只公開數字，不含任何網址或網域（Cofacts 資料只存私有表）。
不列入 Phase 0 判定（2026-12-08 使用者決定）。未滿 MIN_SAMPLE 筆時只寫數字、不算比例。
"""
import statistics
from datetime import date
from typing import Dict, Mapping, Optional, Sequence, Set

from gapcheck.exposure_recheck import is_offline

MIN_SAMPLE = 30
NOT_LISTED = ("", "unlisted")
Row = Mapping[str, str]


def _sources(events: Sequence[Row]) -> Dict[str, Set[str]]:
    """網站 → 取樣後才警告的來源（safebrowsing／isp／jam）與 offline。"""
    out: Dict[str, Set[str]] = {}
    for e in events:
        if e["source"] != "down" or is_offline(e):
            out.setdefault(e["host"], set()).add("offline" if e["source"] == "down" else e["source"])
    return out


def _flags(s: Row, later: Set[str]) -> Dict[str, bool]:
    sb, isp = bool(s.get("sb")), s.get("dns") == "isp_blocked"
    jam = bool(s.get("page_hit")) or s.get("jam_label", "") not in NOT_LISTED
    return {"sb": sb, "isp": isp, "jam": jam,
            "sb_later": "safebrowsing" in later, "isp_later": "isp" in later,
            "jam_later": "jam" in later and not jam,  # 取樣當下頁面規則已警告、之後才列入的不重複算
            "offline": "offline" in later,
            "offline_unwarned": "offline" in later and not (sb or isp or {"safebrowsing", "isp"} & later)}


def group(samples: Sequence[Row], later: Mapping[str, Set[str]]) -> Dict[str, int]:
    flags = [_flags(s, later.get(s["host"], set())) for s in samples]
    keys = _flags({}, set()).keys()
    return {"n": len(samples), **{k: sum(f[k] for f in flags) for k in keys}}


def exposure_stats(samples: Sequence[Row], events: Sequence[Row]) -> Optional[dict]:
    """全部與依 Cofacts 標記分組的計數、取樣日期範圍與延遲中位數；沒有樣本時是 None。"""
    if not samples:
        return None
    later = _sources(events)
    days = sorted(date.fromisoformat(s["sampled_at"]).isoformat() for s in samples)  # 格式不對就拋 ValueError
    scam = [s for s in samples if s.get("cofacts_scam") == "true"]
    other = [s for s in samples if s.get("cofacts_scam") != "true"]
    return {"all": group(samples, later), "scam": group(scam, later), "other": group(other, later),
            "first": days[0], "last": days[-1], "lag": statistics.median(int(s["lag_days"]) for s in samples)}


def _group_text(g: Mapping[str, int]) -> str:
    return (f'when sampled, Safe Browsing {g["sb"]:,}, Taiwan ISP DNS {g["isp"]:,}, JamBrowser {g["jam"]:,}; '
            f'later, Safe Browsing {g["sb_later"]:,}, ISP {g["isp_later"]:,}, JamBrowser {g["jam_later"]:,}')


def _lag_text(lag: float) -> str:
    return f"{lag:g} day" if lag == 1 else f"{lag:g} days"


def render_exposure_row(st: dict) -> str:
    a, s, o = st["all"], st["scam"], st["other"]
    pill = "Measured" if a["n"] >= MIN_SAMPLE else "Collecting"
    status = (f'<span class="pill run">{pill}</span> {a["n"]:,} links sampled {st["first"]} to {st["last"]}, '
              f'a median of {_lag_text(st["lag"])} after people sent them to Cofacts. Warned: '
              f'Safe Browsing {a["sb"]:,}, Taiwan ISP DNS {a["isp"]:,}, JamBrowser {a["jam"]:,} when sampled; '
              f'Safe Browsing {a["sb_later"]:,}, ISP {a["isp_later"]:,}, JamBrowser {a["jam_later"]:,} later. '
              f'{a["offline"]:,} went offline (unreachable 3 days in a row), {a["offline_unwarned"]:,} of them never '
              f'warned by Safe Browsing or ISP DNS. Tagged as scams in Cofacts: {s["n"]:,} ({_group_text(s)}); '
              f'others: {o["n"]:,} ({_group_text(o)}). Rechecked daily for 60 days after sampling; "later" counts '
              f'cover only the days rechecked so far. Not yet checked by a person.')
    return ("\n            <tr><td>Links people forwarded to the Cofacts fact-check bot: which ones Safe Browsing, "
            "Taiwan ISP DNS and JamBrowser warned about</td><td>Tracked, not part of the Phase 0 decision</td>"
            f"<td>{status}</td></tr>\n            ")
