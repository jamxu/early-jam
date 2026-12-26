"""每日搶先偵測：前一天的新註冊網域 → 名稱評分 → 查 Safe Browsing／ISP DNS／165 清單／首頁與同網域子頁面 HTML → 貼風險標籤。

名稱分數過門檻只算候選；有網站證據（Safe Browsing、頁面規則、或名稱規則＋首頁可疑訊號）才標記。
沒有證據的候選寫入 out/watch/candidates.csv，之後 5 天每日重抓，出現證據才標記（evidence 記 cand=列入日）。
舊候選由新到舊分批重抓，超過 RUN_BUDGET 就留到隔天（CI 工作上限 3 小時）。

必須在中華電信（HiNet）線路上執行、不開 VPN；ISP DNS 直接查 168.95.1.1，不看系統 DNS 設定（NAS runner 也能跑）。
模型與 nrd_eval.py 相同（同一組訓練資料），門檻 4.20 ≈ 誤擋率 0.1%（見 out/nrd/summary.txt）。

用法：
    SAFE_BROWSING_API_KEY=xxx python3 daily_watch.py                    # 處理昨天
    SAFE_BROWSING_API_KEY=xxx python3 daily_watch.py --date 2026-11-23  # 補跑指定日
    WATCH_DATE=2026-11-23 SAFE_BROWSING_API_KEY=xxx python3 daily_watch.py  # 同上（CI 手動觸發設這個變數）
"""
import argparse
import csv
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Set, Tuple

from gapcheck.dnscheck import block_page_ips, classify, require_isp_dns, with_retry
from gapcheck.nrdeval import split_positives
from gapcheck.nrdscore import Model, features, fit, score, split_name
from gapcheck.campaign import group_count, promoted_note, seeds, siblings
from gapcheck.ctfeed import ct_domains, merge
from gapcheck.candidates import CANDIDATE_FIELDS, batches_until, new_rows, newest_first, pending as pending_candidates
from gapcheck.pagecheck import NO_PAGE, PageEvidence, decode, is_placeholder, same_site_links, site_evidence
from gapcheck import watch_liveness
from gapcheck.liveness import site_alive
from gapcheck.recheck import EVENT_FIELDS, new_events, pending, weekly
from gapcheck.review import corrected_labels, human_reviews
from gapcheck.risklabel import LABEL_FIELDS, make_row
from gapcheck.safebrowsing import Threats, error_message, http_post, lookup
from gapcheck.whoisds import extract_domains, nrd_url
from nrd_eval import NEG_TRAIN, OUT, TEST_FROM, keep_tlds, load_nrd, load_stopped
from run import resolve_all

STOPPED = Path("out/stopped.csv")
LABELS = Path("out/watch/labels.csv")
EVENTS = Path("out/watch/public_events.csv")
CANDIDATES = Path("out/watch/candidates.csv")
LIVENESS = Path("out/watch/liveness.csv")  # 標記在線檢查（gapcheck/watch_liveness.py）
# tools/ct-watch.mjs 的每日 CSV；CI 由 NAS 唯讀掛載到 /ct（tools/daily-watch-ci.sh 設 CT_DIR）
CT_DIR = Path(os.environ.get("CT_DIR", "out/ct"))
CANDIDATE_DAYS = 5  # 候選列入後每日重抓幾天；12/13 前轉標記的 75 筆有 70 筆在 5 天內
RUN_BUDGET = 80 * 60  # 秒；超過就不再開始重抓下一批舊候選（當天新網域一定跑完）
OLD_BATCH = 100  # 舊候選每批筆數；每批等最慢的網站，批太大會讓超時與閒置變長
DAILY_LOG = Path("out/watch/daily.log")
RECHECK_MAX_AGE = 60  # 標記後每天重查幾天
RECHECK_WEEKLY_UNTIL = 180  # 之後每週重查到標記後幾天
THRESHOLD = 4.20
MODEL = Path(__file__).resolve().parent.parent / "shared" / "nrd-model.json"  # export_model.py 匯出
KNOWN_BLOCK_IPS = {"182.173.0.181"}  # out/sb.csv 中 ISP 停止解析的警示頁
BLOCK_MIN_HOSTS = 5
DNS_WORKERS = 4  # 低並行避免打爆 DoH
PAGE_WORKERS = 12  # 抓頁面另開；CT 接上後每天要抓數千筆，4 條會超過 CI 時間上限
USER_AGENT = "gap-check/1.0"
# LINE 內建瀏覽器（iPhone）：台灣詐騙連結多半從 LINE 進來，有些網站只對手機顯示真正內容
MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Mobile/15E148 Safari Line/14.19.0")
PAGE_MAX_BYTES = 1_000_000
PAGE_TIMEOUT = 10
MAX_SUBPAGES = 10  # 首頁有實際內容時，再抓幾個同網域連結頁面


def fetch_nrd(day: str) -> List[str]:
    path = OUT / f"{day}.txt"
    if not path.exists():
        req = urllib.request.Request(nrd_url(day), headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=120) as resp:
            path.write_text("\n".join(extract_domains(resp.read())) + "\n")
    return path.read_text().split()


def train(stopped: Tuple[List[str], List[str]]) -> Model:
    pos_train, pos_test = stopped
    neg = load_nrd(NEG_TRAIN, set(pos_train) | set(pos_test))
    return fit(keep_tlds(pos_train, {split_name(d)[1] for d in neg}), neg)


def load_model(path: Path = MODEL) -> Model:
    """已提交的權重（與 train() 同一組訓練資料）；NAS 沒有訓練用的新註冊網域檔，不在每次執行時重新訓練。"""
    return json.loads(path.read_text(encoding="utf-8"))["weights"]


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def labeled_domains() -> Set[str]:
    return {r["domain"] for r in read_csv(LABELS)}


def candidates(domains: List[str], model: Model, done: Set[str]) -> List[Tuple[str, float]]:
    scored = ((d, score(d, model)) for d in domains if d not in done)
    return sorted(((d, s) for d, s in scored if s >= THRESHOLD), key=lambda p: -p[1])


def dns_status(hosts: List[str]) -> List[str]:
    pairs = resolve_all(hosts, DNS_WORKERS)
    block = KNOWN_BLOCK_IPS | block_page_ips(filter(None, pairs), BLOCK_MIN_HOSTS)
    return [classify(p[0], p[1], block) if p else "error" for p in pairs]


def fetch_url(url: str, ua: str = USER_AGENT) -> Optional[Tuple[str, str]]:
    """（HTML, 轉址後的最終網址）。只抓 HTML：不執行 JavaScript、不載入其他資源；失敗視為無內容。"""
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    try:
        with urllib.request.urlopen(req, timeout=PAGE_TIMEOUT) as resp:
            return decode(resp.read(PAGE_MAX_BYTES), resp.headers.get_content_charset()), resp.geturl()
    except (OSError, ValueError, OverflowError, http.client.HTTPException):
        return None


def fetch_variant(host: str, ua: str, start: str = "") -> PageEvidence:
    """抓取並判斷一個網站；頁面內容無法解析時視為無內容並記到 stderr，不讓一個網站中斷整批。"""
    try:
        return _fetch_variant(host, ua, start)
    except (ValueError, LookupError, ArithmeticError) as e:
        print(f"{host}：頁面無法解析，略過（{type(e).__name__}: {str(e)[:100]}）", file=sys.stderr)
        return NO_PAGE


def _fetch_variant(host: str, ua: str, start: str) -> PageEvidence:
    """首頁（或 start 指定的網址）有實際內容時，再依序抓最多 MAX_SUBPAGES 個同網域連結頁面。"""
    first = fetch_url(start or f"http://{host}/", ua)
    if not first or not first[0]:
        return NO_PAGE
    home, home_url = first
    links = [] if is_placeholder(home) else same_site_links(home, host, MAX_SUBPAGES)
    fetched = {u: page for u in links if (page := fetch_url(u, ua))}
    final_urls = {"": home_url, **{u: final for u, (_, final) in fetched.items()}}
    return site_evidence(home, [(u, html) for u, (html, _) in fetched.items()], host, final_urls)


def _strength(pg: PageEvidence) -> Tuple[bool, bool]:
    return pg.hit is not None, bool(pg.signals)


def fetch_site(host: str, start: str = "") -> PageEvidence:
    """預設 UA 沒有頁面規則命中時，再用手機 UA 抓一次；手機版證據較強才採用並記 ua=mobile。
    start：從這個網址開始抓（曝光點取樣的原始連結），預設是首頁。"""
    default = fetch_variant(host, USER_AGENT, start)
    if default.hit:
        return default
    mobile = fetch_variant(host, MOBILE_UA, start)
    return mobile._replace(ua="mobile") if _strength(mobile) > _strength(default) else default


def page_hits(hosts: List[str], dns: List[str]) -> List[PageEvidence]:
    live = [h for h, st in zip(hosts, dns) if st in ("live", "isp_differs")]
    with ThreadPoolExecutor(max_workers=PAGE_WORKERS) as pool:
        found = dict(zip(live, pool.map(fetch_site, live)))
    return [found.get(h, NO_PAGE) for h in hosts]


def sb_threats(hosts: List[str]) -> Threats:
    key = os.environ.get("SAFE_BROWSING_API_KEY")
    if not key:
        sys.exit("缺少 SAFE_BROWSING_API_KEY；未查 Safe Browsing 會誤判「當時未公開」，不寫入結果")
    return lookup(hosts, lambda body: with_retry(lambda: http_post(key)(body)))


def _header(path: Path) -> List[str]:
    with path.open(newline="", encoding="utf-8") as f:
        return next(csv.reader(f), [])


def _write_csv(path: Path, rows: List[Dict[str, str]], header: List[str], mode: str) -> None:
    with path.open(mode, newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header, restval="", extrasaction="ignore")
        if mode == "w":
            w.writeheader()
        w.writerows(rows)


def append_rows(rows: List[Dict[str, str]], path: Path = LABELS, fields: List[str] = LABEL_FIELDS) -> None:
    """依檔案既有表頭寫入（雲端拉回的檔案多一欄 reg_day）；表頭缺 fields 的欄位時整檔補上欄位重寫。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    old = _header(path) if path.exists() else []
    header = old + [c for c in fields if c not in old]
    if header == old:
        return _write_csv(path, rows, header, "a")
    tmp = path.with_suffix(".tmp")  # 先寫暫存檔再換名，寫到一半中斷不會留下半截的檔案
    _write_csv(tmp, read_csv(path) + rows if old else rows, header, "w")
    os.replace(tmp, path)


def build_rows(cands: List[Tuple[str, float]], stopped: Set[str], today: str,
               since: Dict[str, str]) -> List[Optional[Dict[str, str]]]:
    """與 cands 對齊；沒有網站證據的位置是 None。since：舊候選 → 列入日。"""
    hosts = [d for d, _ in cands]
    threats, dns = sb_threats(hosts), dns_status(hosts)
    pages = page_hits(hosts, dns)
    return [make_row(d, s, features(d), threats.get(d, set()), st, d in stopped, today, pg.hit,
                     pg.signals, since.get(d, ""), pg.hit_url, pg.ua, pg.signal_words)
            for (d, s), st, pg in zip(cands, dns, pages)]


def run_day(domains: List[str], model: Model, stopped: Set[str],
            today: str) -> Tuple[List[Dict[str, str]], List[Dict[str, str]], int, str]:
    """回傳 (標記列, 新候選列, 候選轉標記筆數, 同批擴散摘要)。"""
    deadline = time.monotonic() + RUN_BUDGET
    labeled, old_rows = labeled_domains(), read_csv(CANDIDATES)
    fresh = candidates(domains, model, labeled | {r["domain"] for r in old_rows})
    old = pending_candidates(old_rows, labeled, today, CANDIDATE_DAYS)
    fresh_results = build_rows(fresh, stopped, today, {}) if fresh else []
    old_results, old_note = recheck_old(newest_first(old), stopped, today, {d: f for d, (f, _) in old.items()}, deadline)
    unlabeled = [c for c, r in zip(fresh, fresh_results) if r is None]
    rows = [r for r in fresh_results + old_results if r]
    seen = labeled | {r["domain"] for r in old_rows} | {d for d, _ in fresh}
    seed_list = seeds(r for r in fresh_results if r)
    spread_rows, spread_cands, note = spread(domains, seed_list, seen, model, stopped, today)
    return (rows + spread_rows, new_rows(unlabeled, today) + spread_cands, sum(r is not None for r in old_results),
            f"{note}；{promoted_note(old_rows, rows, today)}{old_note}")


def recheck_old(todo: List[Tuple[str, float]], stopped: Set[str], today: str, since: Dict[str, str],
                deadline: float) -> Tuple[List[Optional[Dict[str, str]]], str]:
    """舊候選分批重抓到 deadline；回傳 (結果, 有剩下時的摘要)。沒抓到的不改 candidates.csv，隔天再抓。
    結果只涵蓋 todo 的前段（與 todo 對齊到結果長度為止）。"""
    results: List[Optional[Dict[str, str]]] = []
    for batch in batches_until(todo, OLD_BATCH, time.monotonic, deadline):
        results += build_rows(batch, stopped, today, since)
    left = len(todo) - len(results)
    return results, f"；舊候選重抓 {len(results)}／{len(todo)} 筆（超過時間上限，其餘 {left} 筆留到隔天）" if left else ""


def spread(domains: List[str], seed_list: List[str], seen: Set[str], model: Model, stopped: Set[str],
           today: str) -> Tuple[List[Dict[str, str]], List[Dict[str, str]], str]:
    """同批擴散：與今天種子同群的新註冊網域當天就查一次，有證據就標記，其餘列為候選（記下群）。"""
    pairs = siblings(domains, seed_list, seen)
    note = f"擴散：種子 {len(seed_list)} 筆，{group_count(pairs)} 群，新擴散 {len(pairs)} 筆"
    if not pairs:
        return [], [], note
    todo = [(d, score(d, model)) for d, _ in pairs]
    results = build_rows(todo, stopped, today, {})
    rows = [r for r in results if r]
    quiet = [c for c, r in zip(todo, results) if r is None]
    return rows, new_rows(quiet, today, dict(pairs)), f"{note}（當天標記 {len(rows)} 筆）"


def with_ct(domains: List[str], stopped: Set[str], day: str, today: str,
            ct_dir: Path = CT_DIR) -> Tuple[List[str], Set[str], str]:
    """當天 NRD 清單加上昨天與今天的 CT 新網域（gapcheck/ctfeed.py）；回傳 (清單, 只從 CT 來的, 摘要)。
    CT 網域也會成為同批擴散（spread）的對象，所以擴散群數與筆數含 CT；「新註冊 N 筆」仍只算 NRD。"""
    if not ct_dir.is_dir():
        return domains, set(), f"CT：未讀到資料，找不到 {ct_dir}（掛載或 ct-watch 異常）"
    ct = ct_domains(ct_dir, [day, today], stopped, today)
    if not ct:
        return domains, set(), f"CT：{ct_dir} 昨天與今天沒有可併入的網域"
    merged, only_ct = merge(domains, ct)
    return merged, only_ct, f"CT：讀入 {len(ct)} 筆，不在新註冊清單 {len(only_ct)} 筆"


def ct_result(only_ct: Set[str], rows: List[Dict[str, str]], cand_rows: List[Dict[str, str]]) -> str:
    flagged = sum(r["domain"] in only_ct for r in rows)
    quiet = sum(r["domain"] in only_ct for r in cand_rows)
    return f"（只從 CT 來：標記 {flagged} 筆、新候選 {quiet} 筆）"


def describe(e: Exception) -> str:
    """HTTP 錯誤附上伺服器回傳的原因（如 API 金鑰無效）；回應內容不含金鑰。"""
    if not isinstance(e, urllib.error.HTTPError):
        return f"{type(e).__name__} {e}"
    try:
        return f"HTTP {e.code} {e.url.split('?')[0]}：{error_message(e.read())}"
    except OSError:
        return f"HTTP {e.code} {e.url.split('?')[0]}"


def recheck(today: str) -> str:
    """重查標記時未公開的網域，記下第一次被 ISP 擋下或被 Safe Browsing 標記的日期。"""
    labels = read_csv(LABELS)
    todo = pending(labels, read_csv(EVENTS), today, RECHECK_MAX_AGE, RECHECK_WEEKLY_UNTIL)
    if not todo:
        return "重查：無待查網域"
    hosts = sorted(todo)
    late = weekly(labels, today, RECHECK_MAX_AGE) & set(hosts)
    rows = new_events(todo, dict(zip(hosts, dns_status(hosts))), sb_threats(hosts), today, late)
    append_rows(rows, EVENTS, EVENT_FIELDS)
    return f"重查 {len(hosts)} 筆（每日 {len(hosts) - len(late)}、每週 {len(late)}），新公開 {len(rows)} 筆（" + \
        ", ".join(f"{s} {sum(r['source'] == s for r in rows)}" for s in ("isp", "safebrowsing")) + "）"


def replace_csv(rows: List[Dict[str, str]], path: Path, fields: List[str]) -> None:
    """整檔換掉（會刪列的紀錄用）；先寫暫存檔再換名。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    _write_csv(tmp, rows, fields, "w")
    os.replace(tmp, path)


def review_rows(watch_dir: Path) -> Optional[List[dict]]:
    """out/watch 的人工審核（human_reviews）；審核檔讀不了時回 None，在線檢查照標記時的類型。"""
    try:
        return human_reviews([r for f in sorted(watch_dir.glob("review-*.csv")) for r in read_csv(f)])
    except (OSError, ValueError, KeyError, AttributeError, csv.Error) as e:
        print(f"審核檔略過：{e!r}", file=sys.stderr)
        return None


def liveness_recheck(today: str) -> str:
    """詐騙類標記後 1～60 天每天查網站是否還在線，給「在線且未被擋的天數」用（gapcheck/unblocked.py）。
    類型照人工審核修正後的（審核改成詐騙類的也查、改成賭博或違禁品的不查）。"""
    labels = corrected_labels(read_csv(LABELS), review_rows(LABELS.parent))
    events, rows = read_csv(EVENTS), read_csv(LIVENESS)
    todo, quick = (f(labels, events, rows, today) for f in (watch_liveness.due, watch_liveness.unchecked_blocked))
    if not todo and not quick:
        return "標記在線檢查：無待查網域"
    with ThreadPoolExecutor(max_workers=DNS_WORKERS) as pool:
        alive = dict(zip(todo, pool.map(lambda d: site_alive(d, f"https://{d}/", verify=False), todo)))
    if watch_liveness.looks_like_outage(alive):
        raise ValueError(f"{len(alive)} 筆全部連不上，多半是本機網路問題")
    new = watch_liveness.mark_checked(watch_liveness.update(rows, alive, today), quick, today)
    replace_csv(new, LIVENESS, watch_liveness.FIELDS)
    return watch_liveness.summary(len(todo), new)


def record(text: str, log: Path = DAILY_LOG, out=None) -> None:
    """印出結果；手動在終端機執行時也附加到 daily.log（排程時 stdout 已導向 daily.log）。"""
    out = out or sys.stdout
    print(text, file=out, flush=True)
    if out.isatty():
        with log.open("a", encoding="utf-8") as f:
            f.write(text + "\n")


def summary(day: str, total: int, rows: List[Dict[str, str]], new_cands: int, promoted: int) -> str:
    types = Counter(r["risk_type"] for r in rows)
    public = sum(r["public_at_detection"] == "true" for r in rows)
    kinds = ", ".join(f"{k} {n}" for k, n in types.most_common()) or "無"
    return (f"{day}：新註冊 {total:,} 筆，標記 {len(rows)} 筆（{kinds}），其中當時已公開 {public} 筆；"
            f"新候選 {new_cands} 筆，候選轉標記 {promoted} 筆")


def default_day(env: Mapping[str, str], today: date) -> str:
    """WATCH_DATE（CI 手動補跑用）有值就用它，否則昨天；格式錯或不早於今天就停下，不寫入。"""
    given = env.get("WATCH_DATE", "").strip()
    if not given:
        return (today - timedelta(days=1)).isoformat()
    try:
        ok = date.fromisoformat(given) < today
    except ValueError:
        ok = False
    if not ok:
        sys.exit(f"WATCH_DATE={given!r} 不是今天以前的 YYYY-MM-DD，未寫入")
    return given


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=default_day(os.environ, date.today()),
                    help="YYYY-MM-DD，預設昨天；CI 補跑時由環境變數 WATCH_DATE 指定")
    day = ap.parse_args().date
    try:
        require_isp_dns()
        domains = fetch_nrd(day)
        stopped = split_positives(load_stopped(STOPPED), TEST_FROM)
        stopped_set, today = set(stopped[0]) | set(stopped[1]), date.today().isoformat()
        todo, only_ct, ct_note = with_ct(domains, stopped_set, day, today)
        rows, cand_rows, promoted, spread_note = run_day(todo, load_model(), stopped_set, today)
    except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
        sys.exit(f"{day} 失敗，未寫入：{describe(e)}")
    append_rows(rows)
    append_rows(cand_rows, CANDIDATES, CANDIDATE_FIELDS)
    record(summary(day, len(domains), rows, len(cand_rows), promoted))
    record(spread_note)
    record(ct_note + (ct_result(only_ct, rows, cand_rows) if only_ct else ""))
    try:
        record(recheck(date.today().isoformat()))
    except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
        sys.exit(f"重查失敗：{describe(e)}")
    try:  # 失敗不擋當天的標記與推送，只記下來
        record(liveness_recheck(date.today().isoformat()))
    except (OSError, ValueError, KeyError, csv.Error) as e:
        record(f"標記在線檢查失敗，未寫入：{describe(e)}")


if __name__ == "__main__":
    main()
