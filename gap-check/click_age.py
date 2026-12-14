"""實驗 A：Tranco 熱門網站中，註冊未滿 30/60/90/365 天的「新網域」比例。

用法：
    python3 click_age.py --limit 15        # 先跑少量驗證流程
    python3 click_age.py                   # 全量 1,000 筆（約 50 分鐘），可中斷後重跑接續
    python3 click_age.py --report-only     # 只依現有 CSV 出報告
"""
from __future__ import annotations

import argparse
import csv
import random
import time
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from gapcheck.clickage import Sampled, age_days, age_shares, no_rdap_tlds, stratified_sample
from gapcheck.rdap import base_domain
from lag import REQUEST_INTERVAL, lookup_date

STRATA = [("1-1k", 1, 1_000, 200), ("1k-10k", 1_001, 10_000, 300),
          ("10k-100k", 10_001, 100_000, 300), ("100k-1M", 100_001, 1_000_000, 200)]
HEADER = ["rank", "domain", "stratum", "status", "registered"]


def load_tranco(path: Path) -> List[tuple]:
    with path.open(encoding="utf-8") as f:
        return [(int(r), d.strip()) for r, d in csv.reader(f)]


def query_order(sample: List[Sampled], seed: int) -> List[Sampled]:
    """固定洗牌：--limit 15 的結果是 --limit 50 的子集，且各層都會抽到。"""
    order = list(sample)
    random.Random(seed).shuffle(order)
    return order


def load_done(out: Path) -> Dict[str, dict]:
    """已查過的網域（同網域取最後一筆）。"""
    if not out.exists():
        return {}
    with out.open(encoding="utf-8") as f:
        return {row["domain"]: row for row in csv.DictReader(f)}


def is_final(status: str) -> bool:
    """暫時性錯誤（逾時、429、5xx）重跑時再查一次；404 代表沒有 RDAP，不重查。"""
    return not status.startswith("error") or status == "error 404"


def lookup(domain: str) -> tuple:
    base = base_domain(domain)
    return lookup_date(base) if base else ("shared_hosting", None)


def run(targets: List[Sampled], out: Path) -> None:
    done = {d for d, row in load_done(out).items() if is_final(row["status"])}
    todo = [t for t in targets if t[1] not in done]
    print(f"目標 {len(targets)} 筆，已完成 {len(targets) - len(todo)}，待查 {len(todo)}", flush=True)
    is_new = not out.exists()
    with out.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new:
            writer.writerow(HEADER)
        for i, (rank, domain, stratum) in enumerate(todo, 1):
            status, reg = lookup(domain)
            writer.writerow([rank, domain, stratum, status, reg or ""])
            f.flush()
            print(f"[{i}/{len(todo)}] #{rank} {domain} ({stratum}) → {status} {reg or ''}", flush=True)
            time.sleep(REQUEST_INTERVAL)


def fmt_share(v: Optional[float]) -> str:
    return "—" if v is None else f"{v:6.1%}"


def stratum_line(label: str, rows: List[dict], today: date) -> str:
    ages = [age_days(date.fromisoformat(r["registered"]), today) for r in rows if r["registered"]]
    no_rdap = sum(r["status"] == "error 404" for r in rows)
    shares = "  ".join(f"<{t}天 {fmt_share(v)}" for t, v in age_shares(ages).items())
    return f"{label:9} 查詢 {len(rows):4}  有日期 {len(ages):4}  無RDAP {no_rdap:3} ({no_rdap / len(rows):.0%})  {shares}"


def report(rows: List[dict], today: date) -> str:
    lines = [f"報告日期 {today}（比例分母＝有註冊日期的網域）"]
    for label, *_ in STRATA:
        group = [r for r in rows if r["stratum"] == label]
        lines += [stratum_line(label, group, today)] if group else []
    lines.append(stratum_line("全部(未加權)", rows, today))
    others = sorted({r["status"] for r in rows} - {"ok", "error 404"})
    lines.append("其他狀態：" + (", ".join(f"{s} {sum(r['status'] == s for r in rows)}" for s in others) or "無"))
    tlds = no_rdap_tlds((r["domain"], r["status"]) for r in rows)
    lines.append("無 RDAP 的頂級網域：" + (", ".join(f".{t} {n}" for t, n in tlds) or "無"))
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tranco", type=Path, default=Path("out/tranco/top-1m.csv"))
    p.add_argument("--csv", type=Path, default=Path("out/click_age.csv"))
    p.add_argument("--limit", type=int, default=0, help="只查前 N 筆（0＝全部）")
    p.add_argument("--seed", type=int, default=165)
    p.add_argument("--report-only", action="store_true")
    args = p.parse_args()
    args.csv.parent.mkdir(parents=True, exist_ok=True)
    targets = query_order(stratified_sample(load_tranco(args.tranco), STRATA, args.seed), args.seed)
    targets = targets[: args.limit] if args.limit else targets
    if not args.report_only:
        run(targets, args.csv)
    wanted = {t[1] for t in targets}
    rows = [r for d, r in load_done(args.csv).items() if d in wanted]
    print(report(rows, date.today()) if rows else "尚無結果")


if __name__ == "__main__":
    main()
