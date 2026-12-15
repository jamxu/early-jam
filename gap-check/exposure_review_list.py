"""產生 Cofacts 曝光樣本的人工審核清單 out/exposure/review-exposure-YYYYMMDD.csv（Mac 上執行）。

docs/roadmap.md 批次 B「Cofacts 離線測試擴充功能」。有人警告或 Cofacts 標詐騙的全部列入，沒人警告的每個取樣日
固定抽 3 筆（gapcheck/exposure_review.py）；同目錄任何 review-*.csv 已列過的網域不再列入。
填 review_risk_type（phishing、fraud、shop_scam、false_ad、gambling、adult、illegal_goods）或 review_verdict=benign／unsure。
審核檔含網址，只放本機，不 commit（gap-check/out/ 已排除）。Mac 10:30 排程以 tools/exposure-sync.mjs push-reviews
只把已填列的網域與判定推進雲端私有表 exposure_reviews（不含網址與備註），NAS 更新 /progress 時拉回。

用法：
    DATABASE_URL=<cloud> node ../tools/exposure-sync.mjs pull     # 先拉回最新樣本（含 jam_label）
    python3 exposure_review_list.py [--samples out/exposure/samples.csv]
"""
import argparse
import csv
from datetime import date
from pathlib import Path
from typing import Optional, Set

from gapcheck.exposure_review import REVIEW_FIELDS, review_picks

SAMPLES = Path("out/exposure/samples.csv")


def _rows(path: Path) -> list:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def listed_hosts(folder: Path) -> Set[str]:
    return {r["host"] for f in folder.glob("review-*.csv") for r in _rows(f) if r.get("host")}


def write_review_list(samples: Path, folder: Path, today: str) -> Optional[Path]:
    """寫出新的審核清單並回傳路徑；沒有新樣本要審時不寫檔、回傳 None。"""
    picks = review_picks(_rows(samples), listed_hosts(folder))
    if not picks:
        return None
    out = folder / f"review-exposure-{today.replace('-', '')}.csv"
    is_new = not out.exists()  # 同一天再跑一次：附加在後面，不蓋掉已經開始審的列
    with out.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=REVIEW_FIELDS)
        if is_new:
            w.writeheader()
        w.writerows(picks)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--samples", type=Path, default=SAMPLES)
    args = ap.parse_args()
    out = write_review_list(args.samples, args.samples.parent, date.today().isoformat())
    print(f"審核清單：{out}" if out else "審核清單：沒有新的樣本要審")


if __name__ == "__main__":
    main()
