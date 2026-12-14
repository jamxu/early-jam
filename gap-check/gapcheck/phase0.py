"""Phase 0 預估：每日健康檢查多印一行，提醒 12/31 前還要審幾筆（docs/roadmap.md「方向與優先順序」的待辦）。

Phase 0 只算 12/31 以前的詐騙類標記（之後的標記到 1 月底滿不了 30 天），而且要經人工確認。
數字沿用 /progress 第 04 節的 coverage_gap()，兩邊不會對不上；賭博與色情不算進待審。
"""
from datetime import date
from typing import Iterable, Mapping

from gapcheck.coverage_gap import coverage_gap

Row = Mapping[str, str]
DEADLINE = "2026-12-31"
PACE_PER_DAY = 5  # 2026-12-13 使用者決定：每天得審超過 5 筆才趕得完就 WARN


def phase0_counts(labels: Iterable[Row], events: Iterable[Row], reviews: Iterable[Row],
                  as_of: str, since: str, deadline: str = DEADLINE) -> dict:
    """coverage_gap() 的結果，只算標記日不晚於 deadline 的標記。"""
    eligible = [r for r in labels if r["detected_at"].strip()[:10] <= deadline]
    return coverage_gap(eligible, events, reviews, as_of=as_of, since=since)


def days_left(as_of: str, deadline: str = DEADLINE) -> int:
    """距截止日還有幾天；截止日當天是 0，過了是負數。"""
    return (date.fromisoformat(deadline) - date.fromisoformat(as_of[:10])).days


def is_behind(waiting: int, days: int) -> bool:
    """截止前（含當天），待審數超過「剩餘天數 × 每日 5 筆」。"""
    return days >= 0 and waiting > days * PACE_PER_DAY


def forecast_line(gap: Mapping[str, int], days: int, deadline: str = DEADLINE) -> str:
    """和 health.mjs 同格式的一行：OK／WARN、四個數字、截止狀態。"""
    status = "WARN" if is_behind(gap["unreviewed"], days) else "OK  "
    when = f"{days} days to {deadline}" if days >= 0 else f"deadline {deadline} passed"
    hint = f"; review over {PACE_PER_DAY} a day to finish" if status == "WARN" else ""
    return (f'{status} phase0: {gap["young"]} confirmed under 30 days, '
            f'{gap["d30"]} still unblocked at 30 days, {gap["unreviewed"]} waiting for review, {when}{hint}')
