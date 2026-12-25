"""Cofacts 曝光樣本的人工審核清單，與「擴充功能離線測試」統計（/progress 第 04 節 auto:cofacts-extension-row）。

docs/roadmap.md 批次 B「Cofacts 離線測試擴充功能」。擴充功能目前只比對本機 bloom（等於取樣當天 Jam 已列入，
jam_label），還沒有在頁面上跑規則；頁面規則（page_hit，NAS 上用 Python 跑，與 shared/pagecheck.js 一致，
見 test/pagecheck-parity.test.mjs）是加上內容腳本後「會多警告」的部分，所以兩者分開算。

審核清單：有任何一方警告（Safe Browsing、ISP DNS、Jam 已列入、Jam 頁面規則）或 Cofacts 標詐騙的樣本全部列入；
沒人警告的每個取樣日固定抽 UNWARNED_PER_DAY 筆（2026-12-14 使用者決定 3 筆），用來估計大家都漏掉的詐騙。
抽法依網域雜湊排序，重跑結果相同。同一網域在不同天取樣只算最早那一筆。估計詐騙總數時，沒人警告的抽審
依取樣日分層放大（當天沒人警告總數／當天已審筆數）。人工確認滿 MIN_REVIEWED 筆（2026-12-14 使用者決定 50 筆）、
其中沒人警告的抽審滿 MIN_UNWARNED 筆（code review：否則估計值只剩有人警告的詐騙，偵測率會偏高）才公開比例。
「無法判斷」與填了 risky 卻沒填類型的列不計入。只寫數字，不寫網址或網域。
"""
import hashlib
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Set

from gapcheck.coverage_gap import GAP_TYPES
from gapcheck.review import BENIGN, RISK_TYPES, UNSURE

UNWARNED_PER_DAY = 3
MIN_REVIEWED = 50
MIN_UNWARNED = 30
NOT_LISTED = ("", "unlisted")
SOURCES = ("listed", "page", "with_page", "sb", "isp")
REVIEW_FIELDS = ["host", "url", "created_at", "sampled_at", "cofacts_scam", "sb", "dns", "page_hit", "jam_label",
                 "review_reason", "review_verdict", "review_risk_type", "review_note"]
Row = Mapping[str, str]


def warned_by(s: Row) -> Dict[str, bool]:
    listed, page = s.get("jam_label", "") not in NOT_LISTED, bool(s.get("page_hit"))
    return {"listed": listed, "page": page, "with_page": listed or page,
            "sb": bool(s.get("sb")), "isp": s.get("dns") == "isp_blocked"}


def full_review(s: Row) -> bool:
    """有人警告或 Cofacts 標詐騙：一律人工審核。"""
    return any(warned_by(s).values()) or s.get("cofacts_scam") == "true"


def unique_hosts(samples: Iterable[Row]) -> List[Row]:
    """同一網域只留最早取樣的那一筆。"""
    first: Dict[str, Row] = {}
    for s in sorted(samples, key=lambda s: s["sampled_at"]):
        first.setdefault(s["host"], s)
    return list(first.values())


def _draw_key(s: Row) -> str:
    return hashlib.sha256(s["host"].encode()).hexdigest()


def _unwarned_draw(samples: Iterable[Row]) -> List[Row]:
    by_day: Dict[str, List[Row]] = {}
    for s in samples:
        by_day.setdefault(s["sampled_at"], []).append(s)
    return [s for day in sorted(by_day) for s in sorted(by_day[day], key=_draw_key)[:UNWARNED_PER_DAY]]


def _review_row(s: Row, reason: str) -> Dict[str, str]:
    base = {k: s.get(k, "") for k in REVIEW_FIELDS}
    return {**base, "review_reason": reason, "review_verdict": "", "review_risk_type": "", "review_note": ""}


def review_picks(samples: Sequence[Row], reviewed: Set[str]) -> List[Dict[str, str]]:
    """要人工審核的樣本（略過 reviewed 裡已審過的網域）；沒人警告的每天抽法固定，已審的不補抽。"""
    samples = unique_hosts(samples)
    full = sorted((s for s in samples if full_review(s)), key=lambda s: (s["sampled_at"], s["host"]))
    rows = [_review_row(s, "warned" if any(warned_by(s).values()) else "cofacts") for s in full]
    rows += [_review_row(s, "unwarned_sample") for s in _unwarned_draw(s for s in samples if not full_review(s))]
    return [r for r in rows if r["host"] not in reviewed]


def judged(r: Row) -> Optional[str]:
    """人工判定：風險類型、"benign"，或 None（未審、無法判斷、類型不明）。"""
    verdict, risk = r.get("review_verdict", "").strip().lower(), r.get("review_risk_type", "").strip().lower()
    if verdict in UNSURE:
        return None
    if verdict in BENIGN or risk in BENIGN:
        return "benign"
    return risk if risk in RISK_TYPES else None


def _counts(rows: Sequence[Row], labels: Mapping[str, str], source: str) -> Dict[str, int]:
    hit = [s for s in rows if warned_by(s)[source]]
    return {"warned": len(hit), "scam": sum(labels[s["host"]] in GAP_TYPES for s in hit)}


def _per_day(rows: Iterable[Row]) -> Dict[str, List[Row]]:
    out: Dict[str, List[Row]] = {}
    for s in rows:
        if not full_review(s):
            out.setdefault(s["sampled_at"], []).append(s)
    return out


def _scams_est(samples: Sequence[Row], judged_rows: Sequence[Row], labels: Mapping[str, str]) -> float:
    """有人警告的詐騙直接算；沒人警告的依取樣日分層，用當天抽審的詐騙比例放大到當天總數。"""
    scam = lambda s: labels[s["host"]] in GAP_TYPES
    sure = sum(scam(s) for s in judged_rows if full_review(s))
    total, quiet = _per_day(samples), _per_day(judged_rows)
    return sure + sum(sum(map(scam, rows)) * len(total[day]) / len(rows) for day, rows in quiet.items())


def extension_stats(samples: Sequence[Row], reviews: Sequence[Row]) -> dict:
    """各來源在人工確認樣本中警告幾筆、其中幾筆是詐騙類，以及估計的詐騙總數。"""
    samples = unique_hosts(samples)
    hosts = {s["host"] for s in samples}
    labels = {r["host"]: judged(r) for r in reviews if r.get("host") in hosts and judged(r)}
    rows = [s for s in samples if s["host"] in labels]
    return {"reviewed": len(rows), "unwarned_reviewed": sum(not full_review(s) for s in rows),
            "scams_est": _scams_est(samples, rows, labels),
            **{k: _counts(rows, labels, k) for k in SOURCES}}


def _rates(c: Mapping[str, int], scams_est: float) -> str:
    if not c["warned"]:
        return "no warnings"
    found = f'{c["scam"] / scams_est:.0%}' if scams_est else "n/a"
    return f'{c["warned"]:,} warnings, {c["scam"] / c["warned"]:.0%} were scams, caught {found} of scams'


def _status(st: Mapping) -> str:
    if st["reviewed"] < MIN_REVIEWED or st["unwarned_reviewed"] < MIN_UNWARNED:
        return (f'<span class="pill run">Collecting</span> {st["reviewed"]:,} of {MIN_REVIEWED} samples checked by a '
                f'person, {st["unwarned_reviewed"]:,} of {MIN_UNWARNED} of them from the daily draw of links nobody '
                'warned about. Rates appear once both are reached.')
    return (f'<span class="pill run">Measured</span> {st["reviewed"]:,} samples checked by a person, about '
            f'{st["scams_est"]:.0f} scams among them after scaling up the draw of links nobody warned about. '
            f'Extension today (JamBrowser list on the device): {_rates(st["listed"], st["scams_est"])}. '
            f'With on-page rules added: {_rates(st["with_page"], st["scams_est"])}. '
            f'Safe Browsing: {_rates(st["sb"], st["scams_est"])}. Taiwan ISP DNS: {_rates(st["isp"], st["scams_est"])}. '
            'Scams means phishing, investment and other fraud, fake shops and false ads.')


def render_extension_row(st: Mapping) -> str:
    return ("\n            <tr><td>Cofacts links checked offline against the browser extension: how many it would "
            "warn about, how many of those were scams, and how many scams it would miss</td>"
            f"<td>Tracked, not part of the Phase 0 decision</td><td>{_status(st)}</td></tr>\n            ")
