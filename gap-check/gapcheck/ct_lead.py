"""CT 比新註冊網域清單早多少（docs/roadmap.md 批次 D 第 4 項，/progress 第 04 節 auto:ct-lead-row）。

只看 CT 接進每日流程（2026-12-08 起）之後的標記，每個網域：
- CT 首次出現：NAS /ct 每日 CSV（tools/ct-watch.mjs）的 seen_utc 最早值
- 清單可評分時間：NAS /nrd 裡第一次列出它的 YYYY-MM-DD.txt，隔天 09:30（台北）daily-watch 處理那份清單
- 「只有 CT」只算清單連續涵蓋得到的（首次出現前 3 天起都有清單檔），其餘記為 unmeasured
提早時間＝清單可評分時間 − CT 首次出現（小時，可能為負）。兩邊都有才算提早；只在 CT 或只在清單的另外計數。
全部標記一行、詐騙類（GAP_TYPES）一行，賭博與色情會把數字灌大。
"""
import csv
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import AbstractSet, Dict, Iterable, List, Mapping, Optional

from gapcheck.coverage_gap import GAP_TYPES

CT_SINCE = "2026-12-08"  # 第一次 daily-watch 讀到 /ct 的標記日（detected_at）
NRD_READY_UTC = time(1, 30)  # 09:30 台北，daily-watch 處理前一天清單的時間
HOUR_S = 3600
FEED_MARGIN_DAYS = 3  # 網域常在 CT 出現前幾天就註冊，這幾天的清單也要在手上才算「清單沒列」

Row = Mapping[str, str]


def nrd_ready(day: str) -> datetime:
    """清單日 day 的網域，最早在隔天 09:30（台北）被評分。"""
    return datetime.combine(date.fromisoformat(day) + timedelta(days=1), NRD_READY_UTC, tzinfo=timezone.utc)


def _seen(value: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat((value or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _ct_rows(path: Path) -> Iterable[Row]:
    # ct-watch 可能正在寫今天的檔案：最後一行可能只寫一半
    with path.open(encoding="utf-8", errors="replace", newline="") as f:
        yield from csv.DictReader(f)


def ct_first_seen(ct_dir: Path, wanted: AbstractSet[str]) -> Dict[str, datetime]:
    """<ct_dir>/YYYY-MM-DD.csv → {網域: 最早 seen_utc}，只留 wanted 裡的網域。"""
    out: Dict[str, datetime] = {}
    for path in sorted(ct_dir.glob("????-??-??.csv")) if ct_dir.is_dir() else []:
        for r in _ct_rows(path):
            domain, seen = (r.get("domain") or "").strip().lower(), _seen(r.get("seen_utc", ""))
            if domain in wanted and seen and seen.tzinfo:
                out[domain] = min(seen, out.get(domain, seen))
    return out


def nrd_files(nrd_dir: Path) -> List[Path]:
    return sorted(nrd_dir.glob("????-??-??.txt")) if nrd_dir.is_dir() else []


def nrd_first_day(nrd_dir: Path, wanted: AbstractSet[str]) -> Dict[str, str]:
    """<nrd_dir>/YYYY-MM-DD.txt → {網域: 第一次列出的清單日}。"""
    out: Dict[str, str] = {}
    for path in nrd_files(nrd_dir):
        names = {n.lower().rstrip(".") for n in path.read_text(encoding="utf-8", errors="replace").split()}
        for domain in names & wanted:
            out.setdefault(domain, path.stem)
    return out


def _hours(ct: datetime, day: str) -> int:
    return round((nrd_ready(day) - ct).total_seconds() / HOUR_S)


def covered_from(days: List[str]) -> Optional[str]:
    """排序後的清單日裡，最後一段連續不中斷的起始日（NAS 12/08 起才保存，之前有缺）。"""
    if not days:
        return None
    start = days[-1]
    for prev in reversed(days[:-1]):
        if date.fromisoformat(prev) != date.fromisoformat(start) - timedelta(days=1):
            break
        start = prev
    return start


def _measurable(seen: datetime, nrd_from: str, nrd_to: str) -> bool:
    """「只有 CT」要能確定清單沒列：首次出現前 FEED_MARGIN_DAYS 天到當天的清單都在手上。"""
    day = seen.date()
    return date.fromisoformat(nrd_from) <= day - timedelta(days=FEED_MARGIN_DAYS) and day <= date.fromisoformat(nrd_to)


def lead_summary(domains: Iterable[str], ct: Mapping[str, datetime], nrd: Mapping[str, str],
                 nrd_from: str, nrd_to: str) -> dict:
    """一組標記網域的提早時間統計；兩邊都沒有的只算進 total，清單涵蓋不到的 CT 網域算 unmeasured。"""
    ds = set(domains)
    leads = sorted(_hours(ct[d], nrd[d]) for d in ds if d in ct and d in nrd)
    ct_only = [d for d in ds if d in ct and d not in nrd]
    measured = sum(_measurable(ct[d], nrd_from, nrd_to) for d in ct_only)
    return {"total": len(ds), "both": len(leads), "earlier": sum(h > 0 for h in leads),
            "median_h": round(median(leads)) if leads else None,
            "min_h": leads[0] if leads else None, "max_h": leads[-1] if leads else None,
            "only_ct": measured, "unmeasured": len(ct_only) - measured,
            "only_nrd": sum(d in nrd and d not in ct for d in ds)}


def _since(labels: Iterable[Row], scam: bool) -> List[str]:
    return [r["domain"].strip().lower() for r in labels
            if r.get("detected_at", "") >= CT_SINCE and (not scam or r.get("risk_type") in GAP_TYPES)]


def ct_lead(labels: List[Row], ct_dir: Path, nrd_dir: Path) -> Optional[dict]:
    """/ct 或 /nrd 沒有資料時回傳 None（該列保留原樣）。"""
    files = nrd_files(nrd_dir)
    if not files or not ct_dir.is_dir():
        return None
    wanted = set(_since(labels, False))
    ct, nrd = ct_first_seen(ct_dir, wanted), nrd_first_day(nrd_dir, wanted)
    span = (covered_from([f.stem for f in files]), files[-1].stem)
    return {"all": lead_summary(wanted, ct, nrd, *span), "scam": lead_summary(_since(labels, True), ct, nrd, *span),
            "since": CT_SINCE, "nrd_from": span[0], "nrd_to": span[1]}


def _lead_text(s: dict) -> str:
    if not s["both"]:
        return "no flag was in both yet"
    side = "earlier" if s["median_h"] >= 0 else "later"
    return (f'median {abs(s["median_h"])} hours {side} (n = {s["both"]}; {s["earlier"]} of {s["both"]} earlier; '
            f'range {s["min_h"]} to {s["max_h"]} hours)')


def _unmeasured_text(a: dict, r: dict) -> str:
    if not a["unmeasured"]:
        return ""
    return (f'{a["unmeasured"]:,} first seen by CT outside the feed files kept ({r["nrd_from"]} to {r["nrd_to"]}) '
            "could not be measured. ")


def render_ct_lead_row(r: dict) -> str:
    """第 04 節 CT 比新註冊清單早的時間列，自動區 auto:ct-lead-row。"""
    a, s = r["all"], r["scam"]
    pill = "Measured" if a["both"] else "Collecting"
    status = (f'<span class="pill run">{pill}</span> {a["total"]:,} flags since {r["since"]}: {_lead_text(a)}; '
              f'{a["only_ct"]:,} were found only by CT and never appeared in the feed, {a["only_nrd"]:,} only in the feed. '
              f'{_unmeasured_text(a, r)}Phishing, fraud, scam shops and false ads: {s["total"]:,} flags; {_lead_text(s)}; '
              f'{s["only_ct"]:,} only by CT. Lead is when the daily run would score the domain from the feed '
              f'(09:30 Taipei the next day) minus its first sighting in certificate transparency (CT); feed files to {r["nrd_to"]}.')
    return ("\n            <tr><td>How much earlier certificate transparency (CT) sees flagged domains than the "
            f"new-domain feed</td><td>Tracked</td><td>{status}</td></tr>\n            ")
