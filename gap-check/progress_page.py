"""依每日試辦的輸出重算 jam-site/progress.html 的試辦表格（只改 auto 標記之間與日期）。

用法：python3 progress_page.py <jam-site 目錄> [--lead <lead-time.json>] [--data <目錄>]
在 gap-check 目錄執行；數字異常時結束碼非 0、不寫檔。給了 --lead（tools/lead-time.mjs --json 的輸出）
才重算第 04 節的領先時間兩列，沒給就保留頁面原樣。
給了 --data（CI 用 tools/watch-sync.mjs pull 從雲端拉回的目錄）就改讀該目錄的 CSV：註冊日取 reg_day 欄、
每日掃描量取 days.json，不需要 out/nrd/。
給了 --recall（tools/tw165-month.mjs 的輸出）才重算第 04 節「Recall against 165」列；新註冊清單讀 --nrd 目錄
（預設 out/nrd，NAS 上是掛載的 /nrd），沒有檔案時該列照實寫沒有清單。
給了 --ct（NAS 上是掛載的 /ct）才重算第 04 節 CT 比新註冊清單早的時間列（gapcheck/ct_lead.py），一樣讀 --nrd。
給了 --exposure（tools/exposure-sync.mjs pull 寫出 samples.csv、events.csv 的目錄）才重算第 04 節曝光點取樣列
（gapcheck/exposure_stats.py），以及同目錄 review-*.csv 人工審核後的 Cofacts 擴充功能離線測試列（gapcheck/exposure_review.py）。
第 04 節在線且未被擋的天數列讀 liveness.csv（daily_watch.py 每天寫、watch-sync 同步；gapcheck/unblocked.py），
還沒有任何在線紀錄時保留原樣。
"""
import csv
import html
import json
import re
import statistics
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import AbstractSet, Dict, List, Optional, Set, Tuple

from gapcheck.findings import (LEAD_TARGET_DAYS, MIN_SAMPLE, PRECISION_SAMPLE, PRECISION_TARGET, SB_TARGET_SHARE,
                               coverage, render_answer, render_findings_rows, sources)
from gapcheck.comparators import compare, render_type_rows
from gapcheck.coverage_gap import coverage_gap, render_gap_row
from gapcheck.leadstats import lead_summary, sb_share
from gapcheck.pilotchart import has_days_before, KIND_NAMES, render_charts
from gapcheck.review import corrected_labels, flagged_reviews, human_reviews, precision, wilson_lower
from gapcheck.sampling import SAMPLE_MIN, SAMPLE_SHARE, scam_confirmed, split_reviews, stratum_sizes, weighted
from gapcheck.ct_lead import ct_lead, render_ct_lead_row
from gapcheck.exposure_review import extension_stats, render_extension_row
from gapcheck.exposure_stats import exposure_stats, render_exposure_row
from gapcheck.tw165_recall import load_nrd, recall, render_recall_row, wanted_names
from gapcheck.unblocked import render_unblocked_row, unblocked_days

LABELS = Path("out/watch/labels.csv")
EVENTS = Path("out/watch/public_events.csv")
CANDIDATES = Path("out/watch/candidates.csv")
LIVENESS = Path("out/watch/liveness.csv")
REVIEW_GLOB = "review-*.csv"  # out/watch 底下的人工審核檔
NRD_DIR = Path("out/nrd")
DAY_CAP = 70_000  # WhoisDS 免費清單每日上限
METHOD_CHANGED = "2026-11-27"  # 此日起名稱分數只算候選，須有網站證據才標記
MODEL = Path(__file__).resolve().parent.parent / "shared" / "nrd-model.json"  # 與 daily_watch.py 同一份權重
THRESHOLD = 4.20  # daily_watch.THRESHOLD；不匯入 daily_watch，避免帶進網路相關模組


def registration_days(nrd_dir: Path) -> Dict[str, Set[str]]:
    """out/nrd/YYYY-MM-DD.txt → {註冊日: 網域集合}。"""
    files = sorted(nrd_dir.glob("????-??-??.txt"))
    return {f.stem: set(f.read_text(encoding="utf-8").split()) for f in files}


def assign(labels: List[dict], days: Dict[str, Set[str]]) -> Dict[str, List[dict]]:
    """每筆標記歸到最早包含該網域的註冊日；找不到的略過。"""
    out: Dict[str, List[dict]] = {}
    for r in labels:
        day = next((d for d in sorted(days) if r["domain"] in days[d]), None)
        if day:
            out.setdefault(day, []).append(r)
    return out


def _days_between(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _promoted(rows: List[dict], campaign: AbstractSet[str] = frozenset()) -> int:
    """原本是候選、之後頁面出現證據才標記的筆數（evidence 記 cand=列入日）；同批擴散的候選不算。"""
    return sum("cand=" in r.get("evidence", "") and r["domain"] not in campaign for r in rows)


def _split_campaign(cands: Optional[List[dict]]) -> Tuple[List[dict], Set[str]]:
    """(名稱分數候選, 同批擴散候選的網域)：第 02 節只列名稱分數候選，擴散候選另外量測（gapcheck/campaign.py）。"""
    rows = cands or []
    return [c for c in rows if not c.get("seed")], {c["domain"] for c in rows if c.get("seed")}


def day_stat(day: str, rows: List[dict], scored: int, candidates: int = 0,
             campaign: AbstractSet[str] = frozenset()) -> dict:
    first_run = min((r["detected_at"] for r in rows), default=day)
    return {"day": day, "scored": scored, "flagged": len(rows),
            "public": sum(r["public_at_detection"] == "true" for r in rows),
            "kinds": Counter(r["risk_type"] for r in rows), "catch_up": _days_between(day, first_run) > 1,
            "candidates": candidates, "promoted": _promoted(rows, campaign)}


def build_stats(labels: List[dict], days: Dict[str, Set[str]], cands: Optional[List[dict]] = None) -> List[dict]:
    named, campaign = _split_campaign(cands)
    groups, cand_groups = assign(labels, days), assign(named, days)
    return [day_stat(d, groups.get(d, []), len(days[d]), len(cand_groups.get(d, [])), campaign)
            for d in sorted(set(groups) | set(days))]


def stats_from_reg_days(labels: List[dict], scored: Dict[str, int],
                        cands: Optional[List[dict]] = None) -> List[dict]:
    """同 build_stats，但註冊日已在 reg_day 欄（Mac 推送時算好）；缺掃描量的日子記 0，交給 check 擋下。
    有掃描量但沒有標記的日子也列出（標記 0 筆）。"""
    named, campaign = _split_campaign(cands)
    groups, cand_groups = _by_reg_day(labels), _by_reg_day(named)
    return [day_stat(d, groups.get(d, []), scored.get(d, 0), len(cand_groups.get(d, [])), campaign)
            for d in sorted(set(groups) | set(scored))]


def _by_reg_day(rows: List[dict]) -> Dict[str, List[dict]]:
    out: Dict[str, List[dict]] = {}
    for r in rows:
        if r.get("reg_day"):
            out.setdefault(r["reg_day"], []).append(r)
    return out


def lead_days(labels: List[dict], events: List[dict]) -> List[int]:
    """標記日到第一次被 ISP 或 Safe Browsing 公開的天數，每個網域取最早一次。"""
    detected = {r["domain"]: r["detected_at"] for r in labels}
    first: Dict[str, str] = {}
    for e in events:
        if e["domain"] in detected:
            first[e["domain"]] = min(first.get(e["domain"], e["public_at"]), e["public_at"])
    return [_days_between(detected[d], p) for d, p in first.items()]


def check(stats: List[dict], previous_flagged: int) -> None:
    """發布前檢查：有資料、每日不超過上限、總標記數不可減少。"""
    if not stats:
        raise ValueError("沒有任何試辦資料")
    over = [s["day"] for s in stats if not 0 < s["scored"] <= DAY_CAP]
    if over:
        raise ValueError(f"每日掃描量超出範圍：{over}")
    total = sum(s["flagged"] for s in stats)
    if total < previous_flagged:
        raise ValueError(f"總標記數從 {previous_flagged} 減少為 {total}")


def _kinds(counter: Counter) -> str:
    return ", ".join(f"{n} {KIND_NAMES.get(k, k)}" for k, n in counter.most_common())


def _cands(candidates: int, promoted: int) -> str:
    """候選數（之後轉標記數）；改方法前沒有候選的日子顯示 —。"""
    return f"{candidates:,} ({promoted:,})" if candidates or promoted else "—"


def _row(s: dict) -> str:
    star = "*" if s["catch_up"] else ""
    return (f'            <tr><td class="num">{s["day"]}{star}</td><td class="num">{s["scored"]:,}</td>'
            f'<td class="num">{s["flagged"]:,}</td><td class="num">{s["public"]:,}</td>'
            f'<td class="num">{_cands(s["candidates"], s["promoted"])}</td>'
            f"<td>{html.escape(_kinds(s['kinds']) or '—')}</td></tr>\n")


def render_rows(stats: List[dict]) -> str:
    scored, flagged, public, cands, promoted = (sum(s[k] for s in stats) for k in
                                                ("scored", "flagged", "public", "candidates", "promoted"))
    total = (f'            <tr data-flagged="{flagged}"><td><strong>Total</strong></td>'
             f'<td class="num"><strong>{scored:,}</strong></td><td class="num"><strong>{flagged:,}</strong></td>'
             f'<td class="num"><strong>{public:,}</strong></td><td class="num"><strong>{_cands(cands, promoted)}</strong></td>'
             f'<td>{flagged - public:,} flags not yet public, now being re-checked</td></tr>\n')
    return "\n" + "".join(_row(s) for s in stats) + total


def _method_text(stats: List[dict]) -> str:
    """改方法前的資料還在時說明不能直接比較；只剩改方法後的資料時只說明現行規則。"""
    if has_days_before(stats, METHOD_CHANGED):
        return (f"From runs on {METHOD_CHANGED}, a high name score alone no longer flags a domain: "
                "the site itself must show evidence (Safe Browsing, scam-page content, or a brand-like name "
                "on a live homepage), so daily counts drop and are not directly comparable with earlier days. ")
    return ("A high name score alone never flags a domain: the site itself must show evidence (Safe Browsing, "
            "scam-page content, or a brand-like name on a live homepage). Data from before this rule, "
            f"runs before {METHOD_CHANGED}, was removed. ")


def render_note(stats: List[dict], leads: List[int]) -> str:
    parts = []
    if any(s["catch_up"] for s in stats):
        parts.append('* Scored in a later catch-up run, so "already public" was checked some days after registration.')
    daily = [s["day"] for s in stats if not s["catch_up"]]
    if daily:
        parts.append(f"Daily runs cover each registration day from {daily[0]} on.")
    if leads:
        parts.append(f"{len(leads)} re-checked flags were later picked up by an ISP or Safe Browsing, "
                     f"a median of {statistics.median(leads):g} days after JamBrowser flagged them.")
    else:
        parts.append("So far no re-checked flag has been picked up by an ISP or Safe Browsing, so there is no lead time to report yet.")
    parts.append(_method_text(stats) +
                 "A domain with a high name score but no site evidence yet becomes a candidate and is re-fetched daily "
                 "for 14 days; the candidates column shows how many, and in brackets how many were later flagged.")
    parts.append('"Flagged" is not "confirmed": precision is measured on a human-labelled sample (section 04). '
                 "The free registration feed is capped at 70,000 names a day.")
    return f'<p class="note">{html.escape(" ".join(parts), quote=False)}</p>'


def replace_between(page: str, name: str, new: str) -> str:
    start, end = f"<!-- auto:{name} -->", f"<!-- /auto:{name} -->"
    a, b = page.index(start) + len(start), page.index(end)
    return page[:a] + new + page[b:]


OLD_HEAD = "<th>Already public when flagged</th><th>By risk type</th>"
NEW_HEAD = "<th>Already public when flagged</th><th>Candidates (later flagged)</th><th>By risk type</th>"


def update_page(page: str, rows: str, note: str, as_of: str) -> str:
    page = page.replace(OLD_HEAD, NEW_HEAD)  # 表頭在自動區外，舊頁面補上候選欄
    page = replace_between(replace_between(page, "pilot-rows", rows), "pilot-note", note)
    page = re.sub(r'"dateModified": "\d{4}-\d{2}-\d{2}"', f'"dateModified": "{as_of}"', page)
    return re.sub(r"Data as of \d{4}-\d{2}-\d{2}", f"Data as of {as_of}", page)


def _pill(met: bool) -> str:
    return '<span class="pill run">Met</span>' if met else '<span class="pill wait">Below target</span>'


COLLECTING = '<span class="pill run">Collecting</span>'
SAMPLED_ENOUGH = 30  # 抽樣估計至少 30 筆才不標「so far」（2026-12-26）


def _lead_status(lead: dict) -> str:
    if not lead["n"]:
        return f"{COLLECTING} no flag picked up yet; re-checks run daily"
    detail = f'(n = {lead["n"]}, first picked up by {html.escape(sources(lead["by_source"]))})'
    if lead["n"] < MIN_SAMPLE:
        return f'{COLLECTING} median {lead["median"]:g} days so far {detail}'
    return f'{_pill(lead["median"] >= LEAD_TARGET_DAYS)} median {lead["median"]:g} days {detail}'


def _sb_status(earlier: int, total: int) -> str:
    if not total:
        return f"{COLLECTING} no flagged domain marked by Safe Browsing yet"
    if total < MIN_SAMPLE:
        return f"{COLLECTING} {earlier} of {total} so far"
    return f"{_pill(earlier / total >= SB_TARGET_SHARE)} {earlier / total:.0%} ({earlier} of {total})"


def render_lead_rows(lead: dict, sb: Tuple[int, int]) -> str:
    """第 04 節前兩列：領先時間中位數與比 Safe Browsing 早標記的比例。"""
    return ("\n            <tr><td>Median lead over ISP blocking, Safe Browsing and public blocklists</td>"
            f"<td>≥ {LEAD_TARGET_DAYS} days</td><td>{_lead_status(lead)}</td></tr>\n"
            "            <tr><td>Share of scam domains flagged before Safe Browsing</td>"
            f"<td>≥ {SB_TARGET_SHARE:.0%}</td><td>{_sb_status(*sb)}</td></tr>\n            ")


def replace_if_present(page: str, name: str, new: str) -> str:
    """頁面還沒有這個 auto 標記（例如 main 尚未發布這一版）就原樣返回。"""
    return replace_between(page, name, new) if f"<!-- auto:{name} -->" in page else page


def apply_chart(page: str, stats: List[dict]) -> str:
    """第 02 節表格上方的圖表，和表格用同一份每日統計。"""
    return replace_if_present(page, "pilot-chart", render_charts(stats, METHOD_CHANGED))


def update_lead_rows(page: str, rows: str) -> str:
    return replace_if_present(page, "lead-rows", rows)


def _precision_status(s: dict) -> str:
    if not s["n"]:
        return '<span class="pill wait">Waiting</span> no flag reviewed by a person yet'
    unsure = f'; {s["unsure"]} unsure left out' if s["unsure"] else ""
    detail = f'{s["precision"]:.0%}{{}}, 95% lower bound {s["lower"]:.0%} ({s["risky"]} of {s["n"]}{unsure})'
    if s["n"] < PRECISION_SAMPLE:
        return f"{COLLECTING} " + detail.format(" so far")
    return f'{_pill(s["lower"] >= PRECISION_TARGET)} ' + detail.format("")


def _scam_share(s: dict, scams: Optional[int]) -> str:
    """「詐騙」口徑（2026-12-22）：判 risky 的裡面，修正類型後仍是詐騙類的有幾筆。"""
    if scams is None or not s["risky"]:
        return ""
    return f"; {scams} of the {s['risky']} risky ones still scam types after review ({scams / s['risky']:.0%})"


def render_precision_row(s: dict, scams: Optional[int] = None) -> str:
    """第 04 節的精確率列：全審標記的人工審核 risky／(risky+benign)，附 Wilson 95% 下限與詐騙口徑。"""
    return ("\n            <tr><td>Precision of warnings (human-labelled sample of 50; every flag except gambling, "
            f"adult and illegal goods is reviewed)</td><td>≥ {PRECISION_TARGET:.0%}</td>"
            f"<td>{_precision_status(s)}{_scam_share(s, scams)}</td></tr>\n            ")


def _sampled_status(s: dict, population: int) -> str:
    if not s["n"]:
        return f'<span class="pill wait">Waiting</span> none of the {population} flags sampled yet'
    so_far = " so far" if s["n"] < SAMPLED_ENOUGH else ""
    pill = COLLECTING if so_far else '<span class="pill run">Estimate</span>'
    return (f'{pill} {s["precision"]:.0%}{so_far}, 95% lower bound {s["lower"]:.0%} '
            f'({s["risky"]} of {s["n"]} sampled from {population} flags)')


def render_sampled_row(s: dict, population: int) -> str:
    """賭博、色情、違禁品的抽樣估計（批次 L）：不設目標，只標明是估計。"""
    return ("<tr><td>Gambling, adult and illegal-goods warnings, checked on a random sample "
            f"({SAMPLE_SHARE:.0%} of each kind, at least {SAMPLE_MIN})</td><td>Estimate, no target</td>"
            f"<td>{_sampled_status(s, population)}</td></tr>\n            ")


def render_weighted_row(w: Optional[float], sizes: Tuple[int, int]) -> str:
    """兩層依標記數加權的合計點估計；分層抽樣不直接相加，也不算合計的信賴下限。"""
    value = "no flag reviewed yet" if w is None else f"{w:.0%}"
    return ("<tr><td>All warnings together, each group weighted by how many flags it has "
            f"({sizes[0]} reviewed in full, {sizes[1]} sampled)</td><td>Point estimate, no target</td>"
            f"<td>{value}</td></tr>\n            ")


def precision_strata(labels: List[dict], reviews: List[dict]) -> Tuple[dict, dict]:
    """(全審層, 抽樣層) 的精確率；reviews 為 flagged_reviews 的輸出。"""
    full, sampled = split_reviews(labels, reviews)
    return precision(full), precision(sampled)


def render_precision_rows(labels: List[dict], reviews: List[dict]) -> str:
    """第 04 節精確率三列：全審層（有目標）、抽樣層（估計）、加權合計（點估計）。"""
    full_reviews, _ = split_reviews(labels, reviews)
    full, sampled = precision_strata(labels, reviews)
    sizes = stratum_sizes(labels)
    return (render_precision_row(full, scam_confirmed(labels, full_reviews)) + render_sampled_row(sampled, sizes[1])
            + render_weighted_row(weighted(full, sampled, sizes), sizes))


def load_reviews(watch_dir: Path) -> List[dict]:
    return [r for f in sorted(watch_dir.glob(REVIEW_GLOB)) for r in _read_csv(f)]


def safe_reviews(watch_dir: Path) -> Optional[List[dict]]:
    """人工審核（AI 初判不算）；審核檔有問題回傳 None，結論與第 05 節保留原樣（第 04 節照常更新）。"""
    try:
        return human_reviews(load_reviews(watch_dir))
    except (OSError, ValueError, KeyError, AttributeError, csv.Error) as e:
        print(f"審核檔略過：{e!r}", file=sys.stderr)
        return None


def apply_precision(page: str, labels: List[dict], watch_dir: Path) -> str:
    """重算精確率列（只算我們標記過的網域）；審核檔有問題只略過這一列，不擋其他區塊發布。"""
    try:
        reviews = flagged_reviews(labels, human_reviews(load_reviews(watch_dir)))
        return replace_if_present(page, "precision-row", render_precision_rows(labels, reviews))
    except (OSError, ValueError, KeyError, AttributeError, csv.Error) as e:
        print(f"精確率列略過：{e!r}", file=sys.stderr)
        return page


def apply_gap(page: str, labels: List[dict], events: List[dict], reviews: Optional[List[dict]], as_of: str) -> str:
    """第 04 節涵蓋缺口列；審核檔有問題（reviews 為 None）時保留原樣。"""
    if reviews is None:
        return page
    try:
        g = coverage_gap(labels, events, flagged_reviews(labels, reviews), as_of=as_of, since=METHOD_CHANGED)
        return replace_if_present(page, "gap-row", render_gap_row(g))
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as e:
        print(f"涵蓋缺口列略過：{e!r}", file=sys.stderr)
        return page


def apply_unblocked(page: str, labels: List[dict], events: List[dict], rows: List[dict],
                    reviews: Optional[List[dict]], as_of: str) -> str:
    """第 04 節在線且未被擋的天數列；還沒有在線紀錄、或審核檔有問題（reviews 為 None）時保留原樣。"""
    if reviews is None or not rows:
        return page
    try:
        s = unblocked_days(labels, events, rows, flagged_reviews(labels, reviews), as_of=as_of, since=METHOD_CHANGED)
        return replace_if_present(page, "unblocked-row", render_unblocked_row(s))
    except (ValueError, KeyError, AttributeError, TypeError) as e:
        print(f"在線未被擋天數列略過：{type(e).__name__}", file=sys.stderr)
        return page


def apply_answer(page: str, labels: List[dict], reviews: List[dict], lead: dict, groups: List[dict],
                 as_of: str, flagged: Optional[List[dict]] = None) -> str:
    """頂端結論與第 05 節前四列，和第 04 節同一份 lead／依類型對照／精確率數字。
    labels 是審核修正後的類型；精確率要和第 04 節第 1 列一樣依標記當時的類型分層，所以另傳 flagged（原始標記）。"""
    c = coverage(labels, reviews, since=METHOD_CHANGED)
    strata_labels = labels if flagged is None else flagged
    prec = precision_strata(strata_labels, flagged_reviews(strata_labels, reviews))[0]  # 全審層
    page = replace_if_present(page, "answer", render_answer(groups, lead, prec, c, as_of))
    page = replace_if_present(page, "findings-rows", render_findings_rows(c, lead))
    return re.sub(r"(<!-- auto:findings-date -->)[\d-]+", rf"\g<1>{as_of}", page)


def apply_lead(page: str, labels: List[dict], events: List[dict], lead_path: Path,
               reviews: Optional[List[dict]], as_of: str, flagged: Optional[List[dict]] = None) -> str:
    """重算第 04 節、頂端結論與第 05 節；lead 檔或 CSV 有問題只略過這些，不擋第 02 節發布。
    flagged：標記當時類型的原始標記，頭條精確率用（見 apply_answer）。"""
    try:
        payload = json.loads(lead_path.read_text(encoding="utf-8"))
        listed = payload["rows"]
        lead, sb = lead_summary(labels, events, listed), sb_share(labels, events)
        groups = compare(labels, events, listed, payload.get("latest", {}))
        page = update_lead_rows(page, render_lead_rows(lead, sb))
        page = replace_if_present(page, "type-rows", render_type_rows(groups))
        return page if reviews is None else apply_answer(page, labels, reviews, lead, groups, as_of, flagged)
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError) as e:
        print(f"第 04、05 節與結論略過：{e!r}", file=sys.stderr)
        return page


def _recall_summary(payload: dict, labels: List[dict], cands: List[dict], nrd_dir: Path,
                    model: Dict[str, float]) -> dict:
    nrd, days = load_nrd(nrd_dir, payload["month"], wanted_names(payload["domains"]))
    r = recall(payload["domains"], (x["domain"] for x in labels), (c["domain"] for c in cands), nrd, model, THRESHOLD)
    return {**r, "month": payload["month"], "nrd_days": len(days),
            "nrd_from": days[0] if days else None, "nrd_to": days[-1] if days else None}


def apply_recall(page: str, labels: List[dict], cands: List[dict], recall_path: Path, nrd_dir: Path,
                 model: Optional[Dict[str, float]] = None) -> str:
    """第 04 節 165 回收率列；165 資料缺、格式不對或沒有任何月份時保留原樣，不擋其他區塊。"""
    try:
        payload = json.loads(recall_path.read_text(encoding="utf-8"))
        if not payload.get("month") or not payload.get("domains"):
            raise ValueError("165 名單沒有資料")
        model = model if model is not None else json.loads(MODEL.read_text(encoding="utf-8"))["weights"]
        return replace_if_present(page, "recall-row", render_recall_row(_recall_summary(payload, labels, cands, nrd_dir, model)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"165 回收率列略過：{e!r}", file=sys.stderr)
        return page


def apply_ct_lead(page: str, labels: List[dict], ct_dir: Path, nrd_dir: Path) -> str:
    """第 04 節 CT 提早時間列；/ct 或 /nrd 沒有資料、或檔案讀取失敗時保留原樣，不擋其他區塊。"""
    try:
        result = ct_lead(labels, ct_dir, nrd_dir)
    except (OSError, ValueError, KeyError, AttributeError, TypeError, csv.Error) as e:
        print(f"CT 提早時間列略過：{e!r}", file=sys.stderr)
        return page
    if result is None:
        print(f"CT 提早時間列略過：{ct_dir} 或 {nrd_dir} 沒有資料", file=sys.stderr)
        return page
    return replace_if_present(page, "ct-lead-row", render_ct_lead_row(result))


def apply_exposure(page: str, exposure_dir: Path) -> str:
    """第 04 節曝光點取樣列；沒有樣本或檔案壞掉時保留原樣，不擋其他區塊。只寫數字，不寫網址。"""
    try:
        st = exposure_stats(_read_csv(exposure_dir / "samples.csv"), _read_csv(exposure_dir / "events.csv"))
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as e:
        print(f"曝光點取樣列略過：{type(e).__name__}", file=sys.stderr)  # 不印例外內容，避免帶出網址
        return page
    if st is None:
        print("曝光點取樣列略過：沒有樣本", file=sys.stderr)
        return page
    return replace_if_present(page, "exposure-row", render_exposure_row(st))


def _exposure_reviews(exposure_dir: Path) -> List[dict]:
    """Mac 上是 review-*.csv；NAS 上是 exposure-sync pull 從雲端寫出的 reviews-cloud.csv。
    兩者都有時同網域以 Mac 的審核檔為準（可能比上次推送的雲端值新）。"""
    files = [exposure_dir / "reviews-cloud.csv", *sorted(exposure_dir.glob("review-*.csv"))]
    return [r for f in files for r in _read_csv(f)]


def apply_cofacts_extension(page: str, exposure_dir: Path) -> str:
    """第 04 節 Cofacts 擴充功能離線測試列：樣本加上同目錄的 review-*.csv；沒有樣本或檔案壞掉時保留原樣。"""
    try:
        samples = _read_csv(exposure_dir / "samples.csv")
        st = extension_stats(samples, _exposure_reviews(exposure_dir)) if samples else None
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as e:
        print(f"擴充功能離線測試列略過：{type(e).__name__}", file=sys.stderr)  # 不印例外內容，避免帶出網址
        return page
    return replace_if_present(page, "cofacts-extension-row", render_extension_row(st)) if st else page


STORE_URL = "https://chromewebstore.google.com/detail/scam-jammer/pjmopglnogfkaognpdchpljpbjaebcoj"
STORE_LISTED = "2026-12-25"


def render_store_users_row(checked: str, users: Optional[str]) -> str:
    """第 04 節 Chrome 商店使用者數列：照商店頁公布的數字（四捨五入、約每週更新）；商店還沒顯示就寫 Collecting。"""
    link = f'<a href="{STORE_URL}" rel="noopener">Chrome Web Store</a>'
    if users is None:
        status = (f'{COLLECTING} Listed on the {link} since {STORE_LISTED}. '
                  f'The store does not show a user count yet. Checked {html.escape(checked)}.')
    else:
        status = (f'<span class="pill run">Measured</span> {html.escape(users)} users on the {link} as of '
                  f'{html.escape(checked)} (the store’s own rounded figure, updated about weekly). Listed since {STORE_LISTED}.')
    return ("\n            <tr><td>People using the browser extension (Scam Jammer)</td>"
            f"<td>Tracked, not part of the Phase 0 decision</td><td>{status}</td></tr>\n            ")


def apply_store_users(page: str, store_path: Path) -> str:
    """讀 tools/store-users.mjs 的 JSON；沒有或壞掉時保留原樣，不擋其他區塊。"""
    try:
        data = json.loads(store_path.read_text(encoding="utf-8"))
        row = render_store_users_row(str(data["checked"]), None if data["users"] is None else str(data["users"]))
    except FileNotFoundError:
        return page
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"商店使用者數列略過：{type(e).__name__}", file=sys.stderr)
        return page
    return replace_if_present(page, "store-users-row", row)


CONTACT_SAMPLE = 30  # 批次 J：至少 30 筆有判定（不含 unsure）才和目標比較


def _contact_status(s: dict) -> str:
    """聯絡方式審核：correct／(correct+wrong)，附 Wilson 95% 下限；unsure 不算。"""
    n = s["correct"] + s["wrong"]
    if not n:
        return f'<span class="pill wait">Waiting</span> none of the {s["listed"]} listed reviewed by a person yet'
    unsure = f'; {s["unsure"]} unsure left out' if s["unsure"] else ""
    detail = (f'{s["correct"] / n:.0%}{{}}, 95% lower bound {wilson_lower(s["correct"], n):.0%} '
              f'({s["correct"]} of {n} belong to the scam, {s["wrong"]} wrong{unsure}; {s["listed"]} listed now)')
    if n < CONTACT_SAMPLE:
        return f"{COLLECTING} " + detail.format(" so far")
    return f'{_pill(wilson_lower(s["correct"], n) >= PRECISION_TARGET)} ' + detail.format("")


def render_contact_review_row(s: dict) -> str:
    """第 04 節聯絡方式誤標率列：達標前這些聯絡方式不進擴充功能的名單。"""
    return ("\n            <tr><td>Phones, emails and chat accounts listed only because a scam site shows them: "
            "share a person confirmed belong to the scam. Kept out of the browser extension until the target is met</td>"
            f"<td>≥ {PRECISION_TARGET:.0%} (95% lower bound, at least {CONTACT_SAMPLE} reviewed)</td>"
            f"<td>{_contact_status(s)}</td></tr>\n            ")


def apply_contact_reviews(page: str, path: Path) -> str:
    """讀 tools/contact-review.mjs stats 的 JSON；沒有或壞掉時保留原樣，不擋其他區塊。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        s = {k: int(data[k]) for k in ("listed", "correct", "wrong", "unsure")}
    except FileNotFoundError:
        return page
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"聯絡方式審核列略過：{type(e).__name__}", file=sys.stderr)
        return page
    return replace_if_present(page, "contact-review-row", render_contact_review_row(s))


def _stamp_text(latest: dict) -> str:
    missing = [name for name, key in (("OpenTimestamps", "ots"), ("RFC 3161", "tsr")) if not latest.get(key)]
    if not missing:
        return "timestamped by OpenTimestamps and an RFC 3161 time-stamping authority"
    note = f"{' and '.join(missing)} did not answer that day"
    have = [name for name in ("OpenTimestamps", "RFC 3161") if name not in missing]
    return f"timestamped by {have[0]} ({note})" if have else f"not timestamped ({note})"


def render_commitment(index: dict, has_key: bool) -> str:
    """第 04 節每日承諾狀態：最新一天的 root、筆數與時間戳；公鑰檔存在才放連結。"""
    latest = index["latest"]
    day, root = html.escape(str(latest["day"])), html.escape(str(latest["root"]))
    key = ' Public key: <a href="keys/jam-signing.pub.pem">jam-signing.pub.pem</a>.' if has_key else ""
    return (f"Published daily since {html.escape(str(index['started']))}. Latest: "
            f'<a href="commitments/{day}.json">{day}</a>, {int(latest["leaves"]):,} flags, root '
            f"<code>{root[:16]}…</code>, signed and {_stamp_text(latest)}. "
            f'All days: <a href="commitments/index.json">/commitments/index.json</a>.{key}')


def apply_commitment(page: str, site: Path) -> str:
    """讀 jam-site/commitments/index.json（tools/commitments-export.mjs 產生）；沒有或壞掉時保留原樣。"""
    try:
        index = json.loads((site / "commitments" / "index.json").read_text(encoding="utf-8"))
        if not index.get("latest"):
            return page
        new = render_commitment(index, (site / "keys" / "jam-signing.pub.pem").exists())
    except FileNotFoundError:
        return page
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"每日承諾狀態略過：{type(e).__name__}", file=sys.stderr)
        return page
    return replace_if_present(page, "commitment-status", new)


def lead_arg(argv: List[str]) -> Optional[Path]:
    return Path(argv[argv.index("--lead") + 1]) if "--lead" in argv else None


def path_arg(argv: List[str], flag: str, default: Optional[Path] = None) -> Optional[Path]:
    return Path(argv[argv.index(flag) + 1]) if flag in argv else default


def input_paths(argv: List[str]) -> Dict[str, Optional[Path]]:
    """輸入檔位置：預設是 Mac 本機的 out/watch；--data 時全部改讀該目錄，掃描量讀 days.json。"""
    if "--data" not in argv:
        return {"labels": LABELS, "events": EVENTS, "candidates": CANDIDATES, "reviews": LABELS.parent, "days": None,
                "liveness": LIVENESS}
    d = Path(argv[argv.index("--data") + 1])
    return {"labels": d / "labels.csv", "events": d / "public_events.csv", "candidates": d / "candidates.csv",
            "reviews": d, "days": d / "days.json", "liveness": d / "liveness.csv"}


def load_stats(paths: Dict[str, Optional[Path]], labels: List[dict]) -> List[dict]:
    cands = _read_csv(paths["candidates"])
    if paths["days"] is None:
        return build_stats(labels, registration_days(NRD_DIR), cands)
    return stats_from_reg_days(labels, json.loads(paths["days"].read_text(encoding="utf-8")), cands)


def previous_flagged(page: str) -> int:
    m = re.search(r'data-flagged="(\d+)"', page)
    return int(m.group(1)) if m else 0


def _read_csv(path: Path) -> List[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> None:
    site = Path(sys.argv[1])
    page_path, sitemap = site / "progress.html", site / "sitemap.xml"
    paths = input_paths(sys.argv)
    labels, page = _read_csv(paths["labels"]), page_path.read_text(encoding="utf-8")
    stats = load_stats(paths, labels)
    check(stats, previous_flagged(page))
    as_of = max(r["detected_at"] for r in labels)
    events, lead_path = _read_csv(paths["events"]), lead_arg(sys.argv)
    new = update_page(page, render_rows(stats), render_note(stats, lead_days(labels, events)), as_of)
    new = apply_chart(new, stats)
    typed = corrected_labels(labels, safe_reviews(paths["reviews"]))  # 第 04、05 節依審核修正後的類型
    if lead_path:
        new = apply_lead(new, typed, events, lead_path, safe_reviews(paths["reviews"]), as_of, flagged=labels)
    new = apply_precision(new, labels, paths["reviews"])
    new = apply_gap(new, labels, events, safe_reviews(paths["reviews"]), as_of)
    new = apply_unblocked(new, labels, events, _read_csv(paths["liveness"]), safe_reviews(paths["reviews"]), as_of)
    recall_path = path_arg(sys.argv, "--recall")
    if recall_path:
        new = apply_recall(new, labels, _read_csv(paths["candidates"]), recall_path, path_arg(sys.argv, "--nrd", NRD_DIR))
    ct_dir = path_arg(sys.argv, "--ct")
    if ct_dir:
        new = apply_ct_lead(new, typed, ct_dir, path_arg(sys.argv, "--nrd", NRD_DIR))
    exposure_dir = path_arg(sys.argv, "--exposure")
    if exposure_dir:
        new = apply_exposure(new, exposure_dir)
        new = apply_cofacts_extension(new, exposure_dir)
    new = apply_commitment(new, site)
    store_path = path_arg(sys.argv, "--store")
    if store_path:
        new = apply_store_users(new, store_path)
    contacts_path = path_arg(sys.argv, "--contacts")
    if contacts_path:
        new = apply_contact_reviews(new, contacts_path)
    if new == page:
        print("進度頁：數字沒有變化")
        return
    page_path.write_text(new, encoding="utf-8")
    sm = sitemap.read_text(encoding="utf-8")
    sitemap.write_text(re.sub(r"(/progress</loc><lastmod>)[\d-]+", rf"\g<1>{as_of}", sm), encoding="utf-8")
    print(f"進度頁：已更新到 {as_of}（標記 {sum(s['flagged'] for s in stats)} 筆）")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"進度頁未更新：{e}")
