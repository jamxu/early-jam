"""每月評估（165 名單更新後手動執行）：召回率、提前天數、各風險類別數量，並抽樣輸出人工標註用 CSV。

先更新 out/stopped.csv（見 README），再執行：
    python3 monthly_eval.py                 # 評估 stopped.csv 中最新的列入月份
    python3 monthly_eval.py --month 11512   # 指定民國年月
"""
import argparse
import csv
import statistics
from pathlib import Path
from typing import Dict, List, Set

from daily_watch import EVENTS, LABELS, STOPPED, read_csv
from gapcheck.recheck import leads
from gapcheck.risklabel import LABEL_FIELDS
from gapcheck.sources import roc_month_to_iso
from gapcheck.watcheval import first_listed, listed_in, recall, review_sample, type_counts
from nrd_eval import OUT, load_stopped

REVIEW_FIELDS = LABEL_FIELDS + ["review_risk_type", "review_note"]


def load_labels() -> List[Dict[str, str]]:
    with LABELS.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_seen() -> Set[str]:
    seen: Set[str] = set()
    for path in OUT.glob("????-??-??.txt"):
        seen |= set(path.read_text().split())
    return seen


def lead_line(leads) -> str:
    if not leads:
        return "提前天數：無"
    lo, hi = statistics.median(a for a, _ in leads), statistics.median(b for _, b in leads)
    return f"提前天數（列入月份只有月精度）：中位數 {lo:.0f}～{hi:.0f} 天"


def exact_lines(by_domain: Dict[str, Dict[str, str]]) -> List[str]:
    """每日重查得到的精確提前天數（標記日 → 第一次被 ISP 擋下／Safe Browsing 標記）。"""
    found = leads(by_domain, read_csv(EVENTS))
    names = {"isp": "ISP 封鎖", "safebrowsing": "Safe Browsing 標記"}
    return [f"比{names[s]}早：{len(found[s])} 筆，中位數 {statistics.median(found[s]):.0f} 天" if found.get(s)
            else f"比{names[s]}早：尚無資料" for s in names]


def report(month: str, r: Dict, labels: List[Dict[str, str]]) -> List[str]:
    iso = roc_month_to_iso(month)
    in_month = [x for x in labels if x["detected_at"].startswith(iso)]
    fmt = lambda c: ", ".join(f"{k} {n}" for k, n in sorted(c.items(), key=lambda kv: -kv[1])) or "無"
    return [f"{month}（{iso}）新列入且出現在每日 NRD 清單中：{r['seen']} 筆",
            f"事前已標記 {r['caught']} 筆，其中標記時尚未公開 {r['caught_private']} 筆",
            f"召回率：{r['recall']:.1%}", lead_line(r["leads"]),
            f"本月標記數：{len(in_month)}（{fmt(type_counts(in_month))}）",
            f"累計標記數：{len(labels)}（{fmt(type_counts(labels))}）"]


def write_review(rows, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=REVIEW_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows({**r, "review_risk_type": "", "review_note": ""} for r in rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--month", help="民國年月，如 11512；預設為 stopped.csv 中最新月份")
    ap.add_argument("--sample", type=int, default=50, help="人工標註抽樣筆數（預設 50）")
    ap.add_argument("--seed", type=int, default=165)
    args = ap.parse_args()
    first, labels = first_listed(load_stopped(STOPPED)), load_labels()
    month = args.month or max(first.values())
    by_domain = {r["domain"]: r for r in reversed(labels)}  # 同網域保留最早一筆
    lines = report(month, recall(listed_in(first, month), load_seen(), by_domain), labels) + exact_lines(by_domain)
    sample = review_sample(labels, set(first), args.sample, args.seed)
    write_review(sample, LABELS.parent / f"review-{month}.csv")
    lines.append(f"人工標註抽樣：{len(sample)} 筆 → {LABELS.parent / f'review-{month}.csv'}")
    (LABELS.parent / f"monthly-{month}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
