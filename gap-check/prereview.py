"""LLM 預審：替待審清單預填 llm_verdict／llm_risk_type／llm_reason，人再填 review_verdict 與 reviewed_by。

用法（在 gap-check 目錄；需要 Python 3.10 以上與 anthropic 套件，憑證用 `ant auth login` 或 ANTHROPIC_API_KEY）：
  ~/.venvs/jmr-llm/bin/python prereview.py out/watch/pending-review-batchN-YYYYMMDD.csv [--max-usd 5] [--pages]
就地加欄位、不動人工欄位；只送網域、標記類型、標記日與遮蔽後的證據文字。每問完一列就存檔。
執行期間不要編輯同一個檔：編輯器存檔時會蓋掉剛預填的欄位。
--pages 另外送 Mac 本機資料庫已存的首頁標題與文字節錄（不連網站；本機 Supabase 要開著、要有 node 與 tools/page-html.mjs，early-jam 沒有這支），
並重問上次沒看頁面而「無法判斷」的列；看過的首頁擷取日記在 llm_page。
已預填或人已審的列會跳過，所以中斷或到費用上限後，重跑同一個指令會接著做。
"""
import argparse
import csv
import json
import os
import subprocess
from pathlib import Path
from types import MappingProxyType
from typing import Any, Dict, List, Mapping, Optional, Tuple

from gapcheck.prereview import LLM_FIELDS, SCHEMA, SYSTEM, cost_usd, parse_answer, prompt_for, todo
from gapcheck.prereview_page import Page, page_of
from gapcheck.review import flag_key

MODEL = "claude-opus-5-6"
MAX_USD = 5.0
MAX_TOKENS = 4000
FALLBACK_BETA = "server-side-fallback-2026-07-01"
PAGE_TOOL = Path(__file__).resolve().parents[1] / "tools" / "page-html.mjs"
LOCAL_DB = "postgresql://postgres:postgres@127.0.0.1:55322/postgres"


def _ask(client: Any, model: str, row: Dict[str, str], page: Optional[Page]) -> Any:
    return client.beta.messages.create(
        model=model, max_tokens=MAX_TOKENS, system=SYSTEM, betas=[FALLBACK_BETA], fallbacks="default",
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": prompt_for(row, page)}])


def _read(path: Path) -> Tuple[List[Dict[str, str]], List[str]]:
    """(列, 欄位)；有列的格數比表頭多時停下，否則花錢問完才發現存不回去。"""
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows, fields = list(reader), list(reader.fieldnames or [])
    bad = [i + 2 for i, r in enumerate(rows) if None in r]
    if bad:
        raise ValueError(f"{path.name} 第 {bad[0]} 行的格數比表頭多（共 {len(bad)} 行），請先修好")
    return rows, fields


def _write(path: Path, rows: List[Dict[str, str]], fields: List[str]) -> None:
    """先寫暫存檔再換名，中途失敗不會留下寫一半的審核檔。"""
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def _key(row: Dict[str, str]) -> Tuple[str, str]:
    return flag_key(row["domain"], row["detected_at"])


def _save_answer(path: Path, row: Dict[str, str], answer: Dict[str, str]) -> None:
    """重讀最新的檔案、只併入這一列的 llm_* 欄位，執行期間人填的內容不會被蓋掉。"""
    rows, fields = _read(path)
    merged = [{**r, **answer} if _key(r) == _key(row) else r for r in rows]
    _write(path, merged, fields + [c for c in LLM_FIELDS if c not in fields])


def _fill(path: Path, client: Any, model: str, row: Dict[str, str], page: Optional[Page]) -> float:
    """問一列並立刻存檔，回傳這次的費用。"""
    response = _ask(client, model, row, page)
    answer = parse_answer(response)
    if answer:
        _save_answer(path, row, {**answer, "llm_page": page.captured_at if page else ""})
    print(f"{row['domain']}: {answer['llm_verdict'] if answer else f'沒有答案（{response.stop_reason}）'}", flush=True)
    return cost_usd(response)


def load_pages(path: Path) -> Dict[str, Page]:
    """清單上的網域在本機資料庫最近一次存下的首頁；資料庫連不上時整個停下，不默默改成只看證據。"""
    domains = json.dumps([r["domain"] for r in _read(path)[0]])
    done = subprocess.run(["node", str(PAGE_TOOL)], input=domains, capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "DATABASE_URL": LOCAL_DB})
    if done.returncode:
        raise SystemExit(f"讀不到本機資料庫的首頁：{done.stderr.strip()[-500:]}")
    found = {d: page_of(stored) for d, stored in json.loads(done.stdout).items()}
    return {d: p for d, p in found.items() if p}


def page_summary(rows: List[Dict[str, str]], pages: Mapping[str, Page]) -> str:
    """有首頁的筆數與缺首頁的網域；一筆都沒有時停下，免得付費卻沒送出任何頁面。"""
    if not pages:
        raise SystemExit("本機資料庫沒有這份清單的任何首頁，沒有呼叫模型。先確認每日擷取有跑。")
    missing = [r["domain"] for r in rows if r["domain"] not in pages]
    return f"有首頁 {len(rows) - len(missing)}/{len(rows)} 筆；沒有首頁：{'、'.join(missing) or '無'}"


def prefill(path: Path, client: Any, model: str, max_usd: float, pages: Mapping[str, Page] = MappingProxyType({})) -> float:
    """依序預填到費用上限為止（最後一次呼叫可能略微超過），回傳已花費的美元。"""
    spent = 0.0
    for row in todo(_read(path)[0], pages):
        if spent >= max_usd:
            break
        spent += _fill(path, client, model, row, pages.get(row["domain"]))
    print(f"花費 US${spent:.4f}，還有 {len(todo(_read(path)[0], pages))} 筆沒有預填")
    return spent


def main() -> None:
    import anthropic  # 只有實際執行才需要；CI 跑測試時沒有安裝

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", type=Path)
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--max-usd", type=float, default=MAX_USD)
    ap.add_argument("--pages", action="store_true", help="加送本機已存的首頁文字，並重問無法判斷的列")
    args = ap.parse_args()
    pages = load_pages(args.path) if args.pages else {}
    if args.pages:
        print(page_summary(_read(args.path)[0], pages))
    try:
        prefill(args.path, anthropic.Anthropic(), args.model, args.max_usd, pages)
    except anthropic.APIError as e:
        raise SystemExit(f"API 呼叫失敗，已預填的列都已存檔，排除後重跑即可接著做：{e}") from None


if __name__ == "__main__":
    main()
