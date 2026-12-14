"""把每日偵測用的名稱評分模型匯出成 JSON（shared/nrd-model.json），供 Edge Function 的 JS 移植版使用。

附上 Python 算出的樣本分數，JS 測試逐筆比對，確保兩邊特徵與權重一致。
用法：cd gap-check && python3 export_model.py
"""
import json
from datetime import date
from pathlib import Path

from daily_watch import STOPPED, THRESHOLD, train
from gapcheck.nrdeval import split_positives
from gapcheck.nrdscore import score
from nrd_eval import OUT, TEST_FROM, load_stopped

TARGET = Path(__file__).resolve().parent.parent / "shared" / "nrd-model.json"
SAMPLES_PER_SIDE = 150


def sample_domains(stopped) -> list:
    """測試組的詐騙網域 + 最新一天的新註冊網域，各取固定數量（可重現）。"""
    days = sorted(OUT.glob("????-??-??.txt"))
    nrd = days[-1].read_text().split() if days else []
    return stopped[1][:SAMPLES_PER_SIDE] + nrd[:SAMPLES_PER_SIDE]


def main() -> None:
    stopped = split_positives(load_stopped(STOPPED), TEST_FROM)
    model = train(stopped)
    payload = {
        "threshold": THRESHOLD,
        "exported_at": date.today().isoformat(),
        "weights": dict(sorted(model.items())),
        "samples": [[d, score(d, model)] for d in sample_domains(stopped)],
    }
    TARGET.parent.mkdir(exist_ok=True)
    TARGET.write_text(json.dumps(payload, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(f"{len(model)} 個特徵、{len(payload['samples'])} 筆樣本 → {TARGET}")


if __name__ == "__main__":
    main()
