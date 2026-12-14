"""每日健康檢查的 Phase 0 預估行（Mac 10:30 launchd 在 npm run health 之後執行）。

    python3 gap-check/phase0_forecast.py gap-check/out/cloud

讀目錄裡的 labels.csv、public_events.csv、review-*.csv，印一行 OK／WARN；WARN 或讀檔失敗時 exit 1，
讓 launchd 跳 macOS 通知。日期用台北時間的今天。
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gapcheck.phase0 import days_left, forecast_line, phase0_counts
from gapcheck.review import flagged_reviews, human_reviews
from progress_page import METHOD_CHANGED, _read_csv, load_reviews

TAIPEI = timezone(timedelta(hours=8))


def _require(path: Path) -> Path:
    """缺檔時丟 OSError：沒資料要報 FAIL，不能印成「0 筆、OK」。"""
    if not path.exists():
        raise OSError(f"missing {path}")
    return path


def run(watch_dir: Path, as_of: str) -> str:
    """讀 watch_dir 的標記、事件與人工審核，回傳預估行；缺檔或沒有任何標記時丟例外。"""
    labels = _read_csv(_require(watch_dir / "labels.csv"))
    if not labels:
        raise ValueError(f"no flags in {watch_dir / 'labels.csv'}")
    reviews = flagged_reviews(labels, human_reviews(load_reviews(watch_dir)))
    gap = phase0_counts(labels, _read_csv(_require(watch_dir / "public_events.csv")), reviews,
                        as_of=as_of, since=METHOD_CHANGED)
    return forecast_line(gap, days_left(as_of))


def main() -> None:
    today = datetime.now(TAIPEI).date().isoformat()
    try:
        line = run(Path(sys.argv[1]), today)
    except Exception as e:  # 任何讀檔或資料問題都印成一行 FAIL，daily.log 比 traceback 好讀
        print(f"FAIL phase0: {type(e).__name__}: {e}")
        sys.exit(1)
    print(line)
    if line.startswith("WARN"):
        sys.exit(1)


if __name__ == "__main__":
    main()
