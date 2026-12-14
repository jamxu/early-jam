"""曝光點取樣第 1 步：Cofacts 存檔裡民眾轉傳來問的非熱門網址，取樣當下查 Safe Browsing、ISP DNS、Jam 頁面規則。

docs/roadmap.md 批次 B「曝光點取樣基準」。挑樣本見 gapcheck/cofacts.py；結果附加到 out/exposure/samples.csv，
由 tools/exposure-sync.mjs 推到雲端私有表（網址不對外發布）。存檔每週更新，所以「當下」是送出後 0～7 天，
延遲記在 lag_days。存檔最後一天通常只到一半，留到下一份存檔再取樣。

必須在中華電信（HiNet）線路上執行（與 daily_watch.py 相同）。

第 2 步（--recheck，每天執行）：取樣隔天起重查到網站下線，見 gapcheck/exposure_recheck.py，
事件寫到樣本檔旁的 events.csv。

用法：
    SAFE_BROWSING_API_KEY=xxx python3 exposure_sample.py --archive out/cofacts --snapshot 2026-12-05
    SAFE_BROWSING_API_KEY=xxx python3 exposure_sample.py --recheck
"""
import argparse
import csv
import http.client
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Dict, List, Sequence, Tuple

from daily_watch import (DNS_WORKERS, append_rows, describe, dns_status, fetch_site,
                         read_csv, record, sb_threats)
from gapcheck.cofacts import latest_day, load_archive, new_samples, popular_hosts
from gapcheck.dnscheck import require_isp_dns
from gapcheck.exposure_recheck import EVENT_FIELDS, due, index, plan, update
from gapcheck.exposure_recheck import summary as recheck_summary
from gapcheck.liveness import site_alive
from gapcheck.pagecheck import NO_PAGE, PageEvidence
from gapcheck.safebrowsing import Threats, match_key

SAMPLES = Path("out/exposure/samples.csv")
SAMPLE_FIELDS = ["host", "url", "created_at", "cofacts_scam", "snapshot", "sampled_at", "lag_days",
                 "sb", "dns", "page_hit", "page_signals", "page_ua"]
FIRST_DAYS = 7  # 第一次執行往回取幾天
LIVE = ("live", "isp_differs")  # 與 daily_watch.page_hits 相同：連得上才抓頁面

SbCheck = Callable[[List[str]], Threats]
DnsCheck = Callable[[List[str]], List[str]]
PageCheck = Callable[[str, str], PageEvidence]


def lag_days(created_at: str, today: str) -> int:
    return (date.fromisoformat(today) - date.fromisoformat(created_at)).days


def complete_days(created: Dict[str, str]) -> Dict[str, str]:
    """去掉存檔最後一天（快照當天只收到一半）。"""
    last = latest_day(created)
    return {i: at for i, at in created.items() if at[:10] < last}


def since_day(old: Sequence[Dict[str, str]], last_complete: str) -> str:
    """已取樣過的最後一天之後；第一次執行從最後完整日往回 FIRST_DAYS 天。"""
    days = [r["created_at"] for r in old if r.get("created_at")]
    return max(days) if days else (date.fromisoformat(last_complete) - timedelta(days=FIRST_DAYS + 1)).isoformat()


def _pages(samples: List[Dict[str, str]], dns: List[str], page: PageCheck) -> List[PageEvidence]:
    def one(pair):
        s, st = pair
        return page(s["host"], s["url"]) if st in LIVE else NO_PAGE
    with ThreadPoolExecutor(max_workers=DNS_WORKERS) as pool:
        return list(pool.map(one, zip(samples, dns)))


def _row(s: Dict[str, str], today: str, snapshot: str, threats: Threats, dns: str, pg: PageEvidence) -> Dict[str, str]:
    return {**s, "snapshot": snapshot, "sampled_at": today, "lag_days": str(lag_days(s["created_at"], today)),
            "sb": ";".join(sorted(threats.get(match_key(s["url"]), set()))), "dns": dns,
            "page_hit": pg.hit[0] if pg.hit else "", "page_signals": ";".join(pg.signals), "page_ua": pg.ua}


def check_rows(samples: List[Dict[str, str]], today: str, snapshot: str,
               sb: SbCheck, dns: DnsCheck, page: PageCheck) -> List[Dict[str, str]]:
    """Safe Browsing 查原始連結（已去查詢字串），DNS 查網站，頁面從原始連結開始抓。"""
    if not samples:
        return []
    threats, statuses = sb([s["url"] for s in samples]), dns([s["host"] for s in samples])
    pages = _pages(samples, statuses, page)
    return [_row(s, today, snapshot, threats, st, pg) for s, st, pg in zip(samples, statuses, pages)]


AliveCheck = Callable[[str, str], bool]


def _alive_map(todo: Sequence[Dict[str, str]], alive: AliveCheck) -> Dict[str, bool]:
    with ThreadPoolExecutor(max_workers=DNS_WORKERS) as pool:
        return dict(zip((s["host"] for s in todo), pool.map(lambda s: alive(s["host"], s["url"]), todo)))


def recheck_events(samples: Sequence[Dict[str, str]], events: Sequence[Dict[str, str]], today: str,
                   sb: SbCheck, dns: DnsCheck, alive: AliveCheck) -> Tuple[List[Dict[str, str]], int]:
    """第 2 步：(重查後的全部事件, 今天重查的樣本數)；只查各樣本還沒警告過的來源。"""
    todo = due(samples, today)
    if not todo:
        return list(events), 0
    want_sb, want_dns, want_alive = plan(todo, index(events))
    found = sb([s["url"] for s in want_sb]) if want_sb else {}
    threats = {s["host"]: found.get(match_key(s["url"]), set()) for s in want_sb}
    statuses = dns([s["host"] for s in want_dns]) if want_dns else []
    isp = {s["host"] for s, st in zip(want_dns, statuses) if st == "isp_blocked"}
    return update(events, todo, threats, isp, _alive_map(want_alive, alive), today), len(todo)


def write_events(rows: List[Dict[str, str]], path: Path) -> None:
    """整檔換掉（down 列會刪除）；先寫暫存檔再換名。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=EVENT_FIELDS, restval="", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def pick(archive: Path, old: List[Dict[str, str]]) -> List[Dict[str, str]]:
    created, links, scam = load_archive(archive)
    done = complete_days(created)
    if not done:
        return []
    since = since_day(old, latest_day(done))
    return new_samples(done, links, scam, since, {r["host"] for r in old}, popular_hosts(links))


def summary(snapshot: str, rows: List[Dict[str, str]]) -> str:
    count = lambda f: sum(map(f, rows))
    return (f"曝光點取樣（Cofacts {snapshot}）：新樣本 {len(rows)} 筆"
            f"（Cofacts 標詐騙 {count(lambda r: r['cofacts_scam'] == 'true')}）；"
            f"Safe Browsing 警告 {count(lambda r: bool(r['sb']))}、ISP 擋 {count(lambda r: r['dns'] == 'isp_blocked')}、"
            f"Jam 頁面規則 {count(lambda r: bool(r['page_hit']))}")


def recheck_main(samples_path: Path) -> None:
    """第 2 步：每天重查，事件寫到樣本檔旁的 events.csv。"""
    events_path = samples_path.parent / "events.csv"
    try:
        require_isp_dns()
        before = read_csv(events_path)
        rows, checked = recheck_events(read_csv(samples_path), before, date.today().isoformat(),
                                       sb_threats, dns_status, site_alive)
    except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
        sys.exit(f"曝光點重查失敗，未寫入：{describe(e)}")
    write_events(rows, events_path)
    record(recheck_summary(checked, before, rows))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--archive", type=Path, help="Cofacts 存檔 CSV 所在資料夾")
    ap.add_argument("--snapshot", help="存檔版本（Hugging Face lastModified 日期）")
    ap.add_argument("--out", type=Path, default=SAMPLES)
    ap.add_argument("--recheck", action="store_true", help="第 2 步：重查已取樣的網址（每天執行）")
    args = ap.parse_args()
    if args.recheck:
        return recheck_main(args.out)
    if not (args.archive and args.snapshot):
        ap.error("取樣需要 --archive 與 --snapshot")
    try:
        require_isp_dns()
        samples = pick(args.archive, read_csv(args.out))
        rows = check_rows(samples, date.today().isoformat(), args.snapshot, sb_threats, dns_status, fetch_site)
    except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
        sys.exit(f"曝光點取樣失敗，未寫入：{describe(e)}")
    append_rows(rows, args.out, SAMPLE_FIELDS)
    record(summary(args.snapshot, rows))


if __name__ == "__main__":
    main()
