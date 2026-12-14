"""估算詐騙網域從註冊到被政府停止解析的空窗期（RDAP 註冊日期）。

用法：
    python3 lag.py --stopped data/stopped.csv --months 3 --sample 200 --csv out/lag.csv
"""
from __future__ import annotations

import argparse
import csv
import http.client
import os
import time
from collections import Counter
from datetime import date
from pathlib import Path
from typing import List, Optional, Tuple

from gapcheck.dnscheck import with_retry
from gapcheck.rdap import base_domain, fetch_rdap, format_lags, lag_range, registration_date, summarize_lags
from gapcheck.sources import Record, latest_months, parse_stopped
from run import load_text, pick, positive_int

REQUEST_INTERVAL = 3.0  # rdap.org 會限流，逐筆間隔查詢
HEADER = ["host", "base", "month", "category", "status", "registered"]


def lookup_date(domain: str) -> Tuple[str, Optional[str]]:
    try:
        reg = registration_date(with_retry(lambda: fetch_rdap(domain), retries=4, delay=5))
        return ("ok", reg.isoformat()) if reg else ("no_date", None)
    except (OSError, ValueError, http.client.HTTPException) as e:
        return (f"error {getattr(e, 'code', type(e).__name__)}", None)


def unique_bases(records: List[Record]) -> List[Tuple[Record, Optional[str]]]:
    seen, out = set(), []
    for r in records:
        base = base_domain(r.host)
        if base not in seen or base is None:
            seen.add(base)
            out.append((r, base))
    return out


def check(records: List[Record], out: Optional[Path]) -> List[List[str]]:
    """逐筆查詢；每筆查完立即寫入 CSV 並顯示進度，中斷也保有部分結果。"""
    targets, rows = unique_bases(records), []
    with (out.open("w", newline="", encoding="utf-8") if out else open(os.devnull, "w")) as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        for i, (r, base) in enumerate(targets, 1):
            status, reg = lookup_date(base) if base else ("shared_hosting", None)
            rows.append([r.host, base or "", r.month, r.category, status, reg or ""])
            writer.writerow(rows[-1])
            f.flush()
            print(f"[{i}/{len(targets)}] {base or r.host} → {status} {reg or ''}", flush=True)
            time.sleep(REQUEST_INTERVAL if base else 0)
    return rows


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--stopped", type=Path)
    p.add_argument("--months", type=positive_int, default=3)
    p.add_argument("--sample", type=int, default=200)
    p.add_argument("--seed", type=int, default=165)
    p.add_argument("--csv", type=Path)
    args = p.parse_args()
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
    records = pick(latest_months(parse_stopped(load_text(args.stopped)), args.months), args.sample, args.seed)
    rows = check(records, args.csv)
    statuses = ", ".join(f"{k} {v}" for k, v in sorted(Counter(r[4] for r in rows).items()))
    print(f"查詢結果：{statuses}")
    lags = [lag_range(r[2], date.fromisoformat(r[5])) for r in rows if r[5]]
    print(format_lags(summarize_lags(lags)))


if __name__ == "__main__":
    main()
