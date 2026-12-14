"""破口 1 回測：只用註冊當天的特徵，能抓到多少 165 詐騙網域、誤擋多少新註冊網域。

正樣本：out/stopped.csv（依第一次列入月份切分）。負樣本：out/nrd/YYYY-MM-DD.txt（WhoisDS 免費清單）。
用法：python3 nrd_eval.py [--sample 50]
"""
import argparse
import csv
import random
import statistics
from datetime import date
from pathlib import Path
from typing import List, Sequence, Set, Tuple

from gapcheck.nrdeval import curve, recall_at_fpr, split_positives
from gapcheck.nrdscore import Model, explain, fit, score, split_name
from gapcheck.rdap import lag_range

OUT = Path("out/nrd")
TEST_FROM = "11508"  # 115 年 8 月起列入者為測試組
NEG_TRAIN, NEG_TEST, NEG_ALT = ["2026-11-20"], ["2026-11-21", "2026-11-22"], ["2026-11-19"]
FPR_TARGETS = (0.0001, 0.001, 0.01)
TOP_FP = 30


def load_stopped(path: Path) -> List[Tuple[str, str]]:
    with path.open(encoding="utf-8-sig") as f:
        return [(r["民國年月"], r["網域"]) for r in csv.DictReader(f)]


def load_nrd(days: Sequence[str], exclude: Set[str]) -> List[str]:
    found = set()
    for d in days:
        found |= set((OUT / (d + ".txt")).read_text().split())
    return sorted(found - exclude)


def keep_tlds(domains: List[str], tlds: Set[str]) -> List[str]:
    return [d for d in domains if split_name(d)[1] in tlds]


def sample(items: List[str], n: int) -> List[str]:
    return random.Random(0).sample(items, n) if 0 < n < len(items) else items


def write_curve(pts, path: Path) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["threshold", "recall", "fpr"])
        w.writerows(pts)


def lag_lines(model: Model, thr: float) -> List[str]:
    """lag.csv 中有註冊日期的詐騙網域：被抓到的那些，原本要等幾天 ISP 才擋。"""
    with Path("out/lag.csv").open() as f:
        rows = [r for r in csv.DictReader(f) if r["status"] == "ok" and r["registered"]]
    caught = [r for r in rows if score(r["base"], model) >= thr]
    leads = [sum(lag_range(r["month"], date.fromisoformat(r["registered"]))) / 2 for r in caught]
    med = statistics.median(leads) if leads else float("nan")
    return [f"  lag.csv 樣本 {len(rows)} 筆，抓到 {len(caught)} 筆；被抓到者原本距 ISP 封鎖中位數約 {med:.0f} 天"]


def fp_lines(model: Model, neg: List[str], thr: float) -> List[str]:
    fps = sorted((d for d in neg if score(d, model) >= thr), key=lambda d: -score(d, model))
    return [f"  {d}  {score(d, model):.2f}  " + ", ".join(f"{k}:{v:+.1f}" for k, v in explain(d, model)[:4])
            for d in fps[:TOP_FP]]


def target_lines(pts, model, neg_test, neg_alt) -> List[str]:
    lines = []
    for t in FPR_TARGETS:
        p = recall_at_fpr(pts, t)
        if not p:
            lines.append(f"誤擋率 ≤ {t:.2%}：無可用門檻")
            continue
        alt = sum(score(d, model) >= p[0] for d in neg_alt) / max(len(neg_alt), 1)
        lines.append(f"誤擋率 ≤ {t:.2%}：門檻 {p[0]:.2f}，抓到率 {p[1]:.1%}，"
                     f"測試誤擋率 {p[2]:.3%}（11/19 偏斜樣本誤擋率 {alt:.3%}）")
        lines += lag_lines(model, p[0])
    return lines


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=0, help="每組抽樣筆數，0 = 全部")
    n = ap.parse_args().sample
    pos_train, pos_test = split_positives(load_stopped(Path("out/stopped.csv")), TEST_FROM)
    stopped = set(pos_train) | set(pos_test)
    neg_train, neg_test = load_nrd(NEG_TRAIN, stopped), load_nrd(NEG_TEST, stopped)
    tlds = {split_name(d)[1] for d in neg_train}
    kept_train, kept_test = keep_tlds(pos_train, tlds), keep_tlds(pos_test, tlds)
    pos_train, pos_test, neg_train, neg_test = (sample(x, n) for x in (kept_train, kept_test, neg_train, neg_test))
    neg_alt = sample(load_nrd(NEG_ALT, stopped), n)
    model = fit(pos_train, neg_train)
    pts = curve([score(d, model) for d in pos_test], [score(d, model) for d in neg_test])
    OUT.mkdir(parents=True, exist_ok=True)
    write_curve(pts, OUT / "curve.csv")
    weights = sorted(model.items(), key=lambda kv: -kv[1])
    lines = [f"正樣本 訓練 {len(pos_train)} / 測試 {len(pos_test)}（只保留負樣本中出現過的頂級網域）",
             f"負樣本 訓練 {len(neg_train)} / 測試 {len(neg_test)} / 11/19 {len(neg_alt)}",
             "權重最高的特徵：" + ", ".join(f"{k}:{v:+.1f}" for k, v in weights[:12]), ""]
    lines += target_lines(pts, model, neg_test, neg_alt)
    p = recall_at_fpr(pts, 0.001)
    if p:
        lines += ["", f"誤擋率 ≤ 0.1% 門檻下誤擋的前 {TOP_FP} 筆："] + fp_lines(model, neg_test, p[0])
    (OUT / "summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
