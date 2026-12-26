"""產生下一批人工審核清單：詐騙類全部列入，賭博、色情、違禁品每類抽 10%（至少 5 筆）。見 gapcheck/sampling.py。

用法（在 gap-check 目錄，先從雲端拉最新標記，因為 Mac 的 labels.csv 不再更新）：
  DATABASE_URL=<cloud> node ../tools/watch-sync.mjs pull /tmp/watch-pull
  python3 review_batch.py --labels /tmp/watch-pull/labels.csv [--date YYYY-MM-DD]
輸出到 out/watch：pending-review-batchN-YYYYMMDD.csv（填完 reviewed_by／review_verdict 後改名 review-… 才會被推送），
以及 sampling-YYYYMMDD.csv（這次抽到與沒抽到的賭博、色情、違禁品，之後的批次不再抽它們）。
已在任何 review-*.csv、pending-review-*.csv（不論審了沒）或 sampling-*.csv 裡的標記不會再列入。
"""
import argparse
import csv
import re
from datetime import date
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

from gapcheck.review import flag_key
from gapcheck.sampling import draw, is_sampled

WATCH = Path("out/watch")
BATCH_FIELDS = ["domain", "risk_type", "detected_at", "reviewed_by", "reviewed_at", "review_verdict",
                "review_risk_type", "review_note"]
SAMPLING_FIELDS = ["domain", "detected_at", "risk_type", "picked"]
SEEN_GLOBS = ("review-*.csv", "pending-review-*.csv", "sampling-*.csv")
BATCH_NO = re.compile(r"^(?:pending-)?review-batch(\d+)-")


def _read(path: Path) -> List[Dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _write(path: Path, rows: Iterable[Dict[str, str]], fields: List[str]) -> None:
    with path.open("x", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def seen_keys(watch: Path) -> Set[Tuple[str, str]]:
    """已經在審核檔、待審檔或抽樣紀錄裡的標記（網域＋標記日）。"""
    files = [p for g in SEEN_GLOBS for p in watch.glob(g)]
    return {flag_key(r.get("domain"), r.get("detected_at")) for p in files for r in _read(p)}


def next_batch_number(names: Iterable[str]) -> int:
    numbers = [int(m.group(1)) for m in map(BATCH_NO.match, names) if m]
    return max(numbers, default=0) + 1


def _note(r: Dict[str, str]) -> str:
    base = f"來源={r.get('source', '')}；{r.get('evidence', '')}"
    return f"抽樣；{base}" if is_sampled(r["risk_type"]) else base


def _batch_row(r: Dict[str, str]) -> Dict[str, str]:
    return {"domain": r["domain"], "risk_type": r["risk_type"], "detected_at": r["detected_at"], "review_note": _note(r)}


def _sampling_rows(picked: List[Dict[str, str]], skipped: List[Dict[str, str]]) -> List[Dict[str, str]]:
    marked = [(r, "yes") for r in picked if is_sampled(r["risk_type"])] + [(r, "no") for r in skipped]
    return [{**{k: r[k] for k in ("domain", "detected_at", "risk_type")}, "picked": p} for r, p in marked]


REQUIRED = ("domain", "detected_at", "risk_type")


def checked(rows: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """缺網域、標記日或類型的列（壞掉或太短的 CSV 列）不默默放行：整批停下，不寫任何檔。"""
    bad = [i + 2 for i, r in enumerate(rows) if not all((r.get(k) or "").strip() for k in REQUIRED)]
    if bad:
        raise ValueError(f"labels 第 {bad[:5]} 行缺 {'／'.join(REQUIRED)}（共 {len(bad)} 行）")
    return rows


def make_batch(labels: Path, watch: Path, day: str, number: Optional[int] = None) -> Optional[Dict]:
    """寫出待審清單與抽樣紀錄；沒有新標記時不寫檔、回 None；檔案已存在時拋 FileExistsError。
    先寫抽樣紀錄再寫待審清單：中途失敗時，沒抽中的列也已記錄，下次不會重抽。"""
    stamp = day.replace("-", "")
    batch = watch / f"pending-review-batch{number or next_batch_number(p.name for p in watch.iterdir())}-{stamp}.csv"
    sampling = watch / f"sampling-{stamp}.csv"
    if batch.exists() or sampling.exists():
        raise FileExistsError(batch if batch.exists() else sampling)
    seen = seen_keys(watch)
    fresh = [r for r in checked(_read(labels)) if flag_key(r["domain"], r["detected_at"]) not in seen]
    if not fresh:
        return None
    picked, skipped = draw(fresh, day)
    _write(sampling, _sampling_rows(picked, skipped), SAMPLING_FIELDS)
    _write(batch, map(_batch_row, picked), BATCH_FIELDS)
    return {"batch": batch, "sampling": sampling, "picked": picked, "skipped": skipped}


def summary(out: Optional[Dict]) -> str:
    if not out:
        return "沒有新的標記要審。"
    sampled = [r for r in out["picked"] if is_sampled(r["risk_type"])]
    return (f"{out['batch'].name}：全審 {len(out['picked']) - len(sampled)} 筆、抽樣 {len(sampled)} 筆"
            f"（沒抽中 {len(out['skipped'])} 筆不必審，記在 {out['sampling'].name}）")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--labels", type=Path, default=WATCH / "labels.csv")
    ap.add_argument("--watch", type=Path, default=WATCH)
    ap.add_argument("--date", default=date.today().isoformat())
    args = ap.parse_args()
    print(summary(make_batch(args.labels, args.watch, args.date)))


if __name__ == "__main__":
    main()
