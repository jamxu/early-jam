"""驗證「165 已處理的詐騙網域」在 Safe Browsing 與台灣 ISP DNS 上的實際狀態。

必須在中華電信（HiNet）線路上執行、不開 VPN；ISP DNS 直接查 168.95.1.1，不看系統 DNS 設定。

用法：
    SAFE_BROWSING_API_KEY=xxx python3 run.py                 # 最近 3 個月抽 1,000 筆
    python3 run.py --months 1 --sample 0 --csv out/result.csv  # 最近 1 個月全部，不查 Safe Browsing
    python3 run.py --stopped data/stopped.csv                # 使用已下載的 CSV
"""
from __future__ import annotations

import argparse
import csv
import http.client
import sys
import os
import random
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Optional, Sequence, Set, Tuple

from gapcheck.dnscheck import IpSet, block_page_counts, classify, resolve_doh, resolve_isp, with_retry
from gapcheck.report import Row, format_summary, summarize
from gapcheck.safebrowsing import Threats, http_post, lookup
from gapcheck.sources import STOPPED_CSV_URL, Record, latest_months, parse_stopped

Pair = Optional[Tuple[IpSet, IpSet]]


def load_text(path: Optional[Path]) -> str:
    if path:
        return path.read_text(encoding="utf-8-sig")
    with urllib.request.urlopen(STOPPED_CSV_URL, timeout=60) as resp:
        return resp.read().decode("utf-8-sig")


def pick(records: List[Record], sample: int, seed: int) -> List[Record]:
    if sample <= 0 or sample >= len(records):
        return records
    return sorted(random.Random(seed).sample(records, sample), key=lambda r: (r.month, r.host))


def resolve_pair(host: str) -> Pair:
    try:
        return resolve_isp(host), resolve_doh(host)
    except (OSError, ValueError, http.client.HTTPException):
        return None  # 重試後仍失敗，標為 error，不判定


def resolve_all(hosts: Sequence[str], workers: int) -> List[Pair]:
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(resolve_pair, hosts))


def sb_flags(hosts: Sequence[str]) -> Optional[Threats]:
    key = os.environ.get("SAFE_BROWSING_API_KEY")
    if not key:
        return None
    try:
        return lookup(hosts, lambda body: with_retry(lambda: http_post(key)(body)))
    except (OSError, ValueError, http.client.HTTPException) as e:
        print(f"Safe Browsing 查詢失敗，略過：{type(e).__name__} {getattr(e, 'code', '')}", file=sys.stderr)
        return None


def to_row(record: Record, pair: Pair, block_ips: Set[str], flagged: Optional[Threats]) -> Row:
    isp, public = pair or (frozenset(), frozenset())
    dns = classify(isp, public, block_ips) if pair else "error"
    sb = None if flagged is None else record.host in flagged
    return Row(record.host, record.month, record.category, dns, sb, " ".join(sorted(isp)), " ".join(sorted(public)))


def write_csv(rows: List[Row], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(Row._fields)
        writer.writerows(rows)


def positive_int(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("必須 ≥ 1")
    return n


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stopped", type=Path, help="本機的停止解析 CSV；省略則從政府開放資料下載")
    p.add_argument("--months", type=positive_int, default=3, help="取最近幾個月（預設 3）")
    p.add_argument("--sample", type=int, default=1000, help="隨機抽樣筆數，0 表示全部（預設 1000）")
    p.add_argument("--seed", type=int, default=165)
    p.add_argument("--workers", type=positive_int, default=16, help="DNS 查詢並行數（預設 16）")
    p.add_argument("--block-min-hosts", type=int, default=5, help="多少網域共用同一 IP 才視為警示頁")
    p.add_argument("--csv", type=Path, help="逐筆結果輸出路徑")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    records = pick(latest_months(parse_stopped(load_text(args.stopped)), args.months), args.sample, args.seed)
    if not records:
        sys.exit("清單中沒有可用的網域")
    hosts = [r.host for r in records]
    print(f"月份 {records[0].month} ~ {records[-1].month}，檢查 {len(hosts):,} 筆網域…")
    pairs = resolve_all(hosts, args.workers)
    counts = block_page_counts(filter(None, pairs))
    block_ips = {ip for ip, n in counts.items() if n >= args.block_min_hosts}
    print("ISP 警示頁 IP：" + (", ".join(f"{ip}（{counts[ip]} 筆）" for ip in sorted(block_ips)) or "無"))
    flagged = sb_flags(hosts)
    rows = [to_row(r, p, block_ips, flagged) for r, p in zip(records, pairs)]
    if args.csv:
        write_csv(rows, args.csv)
    print(format_summary(summarize(rows)))


if __name__ == "__main__":
    main()
