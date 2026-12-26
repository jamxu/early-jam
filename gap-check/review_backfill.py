"""把 out/watch/review-*.csv 的人工判定回填到 labels.csv 的 reviewed_by／reviewed_at，並印出精確率。

用法（在 gap-check 目錄）：python3 review_backfill.py
只有填了 reviewed_by 的列才算人工判定；寫入前把原檔備份成 labels.csv.bak，沒有變化就不寫。
"""
import csv
import os
import shutil
from datetime import date
from pathlib import Path

from gapcheck.review import backfill, flagged_reviews, human_reviews, precision
from gapcheck.risklabel import LABEL_FIELDS
from gapcheck.sampling import split_reviews
from progress_page import LABELS, _read_csv, load_reviews


def _fields(path: Path) -> list:
    """原檔欄位在前，補上 LABEL_FIELDS 裡缺的，額外欄位不會遺失。"""
    with path.open(encoding="utf-8") as f:
        header = next(csv.reader(f), [])
    return header + [c for c in LABEL_FIELDS if c not in header]


def write_labels(rows: list, path: Path) -> None:
    """先備份、寫暫存檔，再整檔替換，中途失敗不會留下半個 labels.csv。"""
    shutil.copy2(path, path.with_name(path.name + ".bak"))
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=_fields(path))
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def summary(s: dict) -> str:
    if not s["n"]:
        return f"人工審核 0 筆（unsure {s['unsure']} 筆不計）"
    return (f"人工審核 {s['n']} 筆：精確率 {s['precision']:.1%}，Wilson 95% 下限 {s['lower']:.1%}"
            f"（risky {s['risky']}、benign {s['n'] - s['risky']}、unsure {s['unsure']} 筆不計）")


def main() -> None:
    labels = _read_csv(LABELS)
    reviews = human_reviews(load_reviews(LABELS.parent))
    filled, unmatched = backfill(labels, reviews, today=date.today().isoformat())
    if filled != labels:
        write_labels(filled, LABELS)
        print(f"已回填 labels.csv（備份 {LABELS.name}.bak）")
    if unmatched:
        print(f"labels.csv 找不到 {len(unmatched)} 筆（網域＋標記日不符）：{', '.join(unmatched)}")
    full, sampled = split_reviews(labels, flagged_reviews(labels, reviews))  # 分層，和 /progress 第 04 節一致
    print("全審（賭博、色情、違禁品以外）：" + summary(precision(full)))
    print("抽樣估計（賭博、色情、違禁品）：" + summary(precision(sampled)))


if __name__ == "__main__":
    main()
