"""進度頁第 02 節的圖表：每日數量的對數折線圖，與每日各風險類型標記數的對數折線圖。

輸出內嵌 SVG（不需要 JavaScript，頁面 CSP 不用改）；滑鼠移到某一天用 SVG <title> 列出當天各線數值，
精確數字仍以下方表格為準（表格也是圖表的無障礙替代）。配色取 dataviz 參考調色盤，已用驗證腳本檢查色盲可辨性。
"""
import html
import math
from collections import Counter
from datetime import date, timedelta
from typing import List, Optional, Sequence, Tuple

KIND_NAMES = {"suspicious_new": "suspicious new", "shop_scam": "scam shop", "false_ad": "false ad"}
# (欄位, 名稱, 顏色)；顏色跟著資料走，固定順序，不依名次換色
SERIES = (("flagged", "Flagged", "#257de0"), ("public", "Already public", "#f47230"),
          ("candidates", "Candidates", "#00b894"), ("promoted", "Later flagged", "#f2a600"))
KIND_COLORS = {"phishing": "#257de0", "fraud": "#f47230", "shop_scam": "#00b894", "gambling": "#f2a600",
               "adult": "#ee7fac", "suspicious_new": "#008a17", "false_ad": "#6a4ce2", "other": "#8c9691"}
KINDS = tuple(KIND_COLORS)  # 圖例與折線的順序；不在清單裡的類型（gore、malware…）併入 other

W, LEFT, RIGHT, TOP, BOTTOM = 820, 52, 200, 30, 40  # RIGHT 放得下「Already public 12,345」
LINE_H = 330
LABEL_GAP = 16
MAX_X_LABELS = 12
X_PAD = 24  # 第一天和最後一天離座標軸的距離，點才不會壓到刻度字


def _esc(text: str) -> str:
    return html.escape(str(text))


def kind_name(kind: str) -> str:
    return KIND_NAMES.get(kind, kind)


def log_y(value: float, top_value: float, top: float, bottom: float) -> float:
    """log10(1+值) 刻度：0 在底線、top_value 在頂端，每個十倍等距。"""
    frac = math.log10(value + 1) / math.log10(top_value + 1)
    return bottom - frac * (bottom - top)


def _top_value(values: Sequence[float]) -> int:
    return 10 ** max(1, math.ceil(math.log10(max([*values, 1]) + 1)))


def spread(ys: Sequence[float], gap: float, limit: float = math.inf) -> List[float]:
    """標籤 y 座標由上往下推開到至少相距 gap；超過 limit 的再由下往上收回。回傳順序和輸入相同。"""
    order = sorted(range(len(ys)), key=lambda i: (ys[i], i))
    out = list(ys)
    for prev, i in zip([None] + order, order):
        out[i] = ys[i] if prev is None else max(ys[i], out[prev] + gap)
    for nxt, i in zip([None] + order[::-1], order[::-1]):
        out[i] = min(out[i], limit if nxt is None else out[nxt] - gap)
    return out


def kind_counts(kinds: Counter) -> List[Tuple[str, int]]:
    folded: Counter = Counter()
    for k, n in kinds.items():
        folded[k if k in KINDS else "other"] += n
    return [(k, folded[k]) for k in KINDS if folded[k] > 0]


def _xs(stats: List[dict]) -> List[float]:
    """依日曆日排 x：統計只含有標記的日子，缺的日子留出空隔，不會被壓掉。"""
    start, width = LEFT + X_PAD, W - LEFT - RIGHT - 2 * X_PAD
    offsets = [(date.fromisoformat(s["day"]) - date.fromisoformat(stats[0]["day"])).days for s in stats]
    span = offsets[-1]
    return [start + width / 2] if not span else [start + width * o / span for o in offsets]


def _value(s: dict, key: str) -> Optional[int]:
    """候選欄在改方法前不存在（表格顯示 —），畫成缺口而不是 0。"""
    if key in ("candidates", "promoted") and not (s["candidates"] or s["promoted"]):
        return None
    return s[key]


def _x_labels(stats: List[dict], xs: List[float], baseline: float) -> str:
    step = math.ceil(len(stats) / MAX_X_LABELS)
    return "".join(f'<text class="x-label" x="{x:.1f}" y="{baseline + 22}" text-anchor="middle">{_esc(s["day"][5:])}</text>'
                   for i, (s, x) in enumerate(zip(stats, xs)) if (len(stats) - 1 - i) % step == 0)  # 最新一天一定有標籤


def _y_grid(ticks: Sequence[Tuple[float, str]]) -> str:
    return "".join(f'<line class="grid" x1="{LEFT}" x2="{W - RIGHT}" y1="{y:.1f}" y2="{y:.1f}"/>'
                   f'<text class="y-label" x="{LEFT - 8}" y="{y + 4:.1f}" text-anchor="end">{label}</text>'
                   for y, label in ticks)


def _half_step(xs: List[float]) -> float:
    return min(b - a for a, b in zip(xs, xs[1:])) / 2 if len(xs) > 1 else 20


def _catch_up_band(stats: List[dict], xs: List[float], bottom: float) -> str:
    idx = [i for i, s in enumerate(stats) if s["catch_up"]]
    if not idx:
        return ""
    x0 = max(xs[idx[0]] - _half_step(xs), LEFT)
    x1 = min(xs[idx[-1]] + _half_step(xs), W - RIGHT)
    return (f'<rect class="band" x="{x0:.1f}" y="{TOP}" width="{x1 - x0:.1f}" height="{bottom - TOP}"/>'
            f'<text class="note-label" x="{x0 + 4:.1f}" y="{TOP - 10}">Catch-up run</text>')


METHOD_CAPTION = (" The dashed line is the same method change as above: from then on a name score alone "
                  "no longer flags a domain, so suspicious new drops to zero.")


def has_days_before(stats: List[dict], method_changed: str) -> bool:
    """有沒有改方法前的註冊日（改方法那天跑的是前一天註冊的網域）。"""
    first_day = (date.fromisoformat(method_changed) - timedelta(days=1)).isoformat()
    return any(s["day"] < first_day for s in stats)


def _method_line(stats: List[dict], xs: List[float], bottom: float, method_changed: str,
                 labelled: bool = True) -> str:
    """改方法那天跑的是前一天註冊的網域，所以分界畫在該註冊日之前。"""
    first_day = (date.fromisoformat(method_changed) - timedelta(days=1)).isoformat()
    i = next((i for i, s in enumerate(stats) if s["day"] >= first_day), 0)
    if i == 0:
        return ""
    x = (xs[i - 1] + xs[i]) / 2
    label = f'<text class="note-label" x="{x + 6:.1f}" y="{TOP - 10}">Site evidence required →</text>'
    return f'<line class="method" x1="{x:.1f}" x2="{x:.1f}" y1="{TOP}" y2="{bottom}"/>' + (label if labelled else "")


def _path(points: List[Tuple[float, float]]) -> str:
    return "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in points)


def _dot(x: float, y: float, color: str) -> str:
    return f'<circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}"/>'


def day_title(day: str, items: List[Tuple[str, Optional[int]]], ranked: bool) -> str:
    """一天一個滑鼠提示，列出當天每條線的值；ranked 時略過 0 並由多到少排。"""
    shown = [(n, v) for n, v in items if v is not None and (v or not ranked)]
    if ranked:
        shown = sorted(shown, key=lambda nv: -nv[1])
    return f"{day} · " + (" · ".join(f"{n} {v:,}" for n, v in shown) if shown else "no flags")


def _day_hits(stats: List[dict], series, xs: List[float], bottom: float, ranked: bool) -> str:
    """每天一欄透明感應區（疊在點上），重疊的點不會互相遮住提示。"""
    half = _half_step(xs)
    out = []
    for i, (s, x) in enumerate(zip(stats, xs)):
        x0, x1 = max(x - half, LEFT), min(x + half, W - RIGHT)
        title = day_title(s["day"], [(n, v[i]) for n, _, v in series], ranked)
        out.append(f'<g class="day"><rect class="hit" x="{x0:.1f}" y="{TOP}" width="{x1 - x0:.1f}" '
                   f'height="{bottom - TOP}"/><line class="guide" x1="{x:.1f}" x2="{x:.1f}" y1="{TOP}" '
                   f'y2="{bottom}"/><title>{_esc(title)}</title></g>')
    return "".join(out)


def _runs(points: List[Optional[Tuple[float, float]]]) -> List[List[Tuple[float, float]]]:
    """缺值（None）處斷開成數段折線。"""
    runs: List[List[Tuple[float, float]]] = [[]]
    for p in points:
        if p is None:
            runs.append([])
        else:
            runs[-1].append(p)
    return [r for r in runs if len(r) > 1]


def _series_marks(color: str, values: List[Optional[int]], xs: List[float], y) -> str:
    points = [None if v is None else (x, y(v)) for v, x in zip(values, xs)]
    dots = [_dot(p[0], p[1], color) for p in points if p]
    lines = "".join(f'<path class="series-line" d="{_path(r)}" stroke="{color}"/>' for r in _runs(points))
    return f'<g class="series">{lines}{"".join(dots)}</g>' if dots else ""


def _end_labels(series: List[Tuple[str, str, List[Optional[int]]]], y) -> str:
    """每條線右端標名稱與整段期間累計（直接標註，不只靠顏色辨識）。series 是 (名稱, 顏色, 每日值)。

    標籤位置跟著線的最後一點，數字是累計：最後一天常是 0，標最新值會讓人以為整段都是 0。"""
    ends = []
    for name, color, values in series:
        last = next((v for v in reversed(values) if v is not None), None)
        if last is not None:
            ends.append((name, color, sum(v for v in values if v is not None), y(last)))
    ys = spread([e[3] for e in ends], LABEL_GAP, limit=LINE_H - BOTTOM)
    x = W - RIGHT + 12
    head = f'<text class="end-label" x="{x}" y="{TOP - 10}">Total</text>'
    return head + "".join(f'<line x1="{x}" x2="{x + 10}" y1="{ly:.1f}" y2="{ly:.1f}" stroke="{color}" stroke-width="3"/>'
                   f'<text class="end-label" x="{x + 15}" y="{ly + 4:.1f}">{_esc(name)} {v:,}</text>'
                   for (name, color, v, _), ly in zip(ends, ys))


def _legend(items: List[Tuple[str, str]]) -> str:
    return '<ul class="chart-legend">' + "".join(
        f'<li><i style="background:{c}"></i>{_esc(n)}</li>' for n, c in items) + "</ul>"


def _svg(uid: str, height: int, title: str, desc: str, body: str) -> str:
    return (f'<div class="chart-scroll"><svg viewBox="0 0 {W} {height}" role="img" '
            f'aria-labelledby="{uid}-t {uid}-d"><title id="{uid}-t">{_esc(title)}</title>'
            f'<desc id="{uid}-d">{_esc(desc)}</desc>{body}</svg></div>')


def _log_ticks(top_value: int, y) -> List[Tuple[float, str]]:
    return [(y(0), "0")] + [(y(10 ** p), f"{10 ** p:,}") for p in range(int(math.log10(top_value)) + 1)]


def _log_lines(stats: List[dict], series: List[Tuple[str, str, List[Optional[int]]]], method_changed: str,
               axis_title: str, labelled: bool = True, ranked: bool = False) -> str:
    """共用的對數折線圖內容：補跑區、刻度、改方法分界、每條線與右端標籤、x 軸。"""
    bottom, xs = LINE_H - BOTTOM, _xs(stats)
    top_value = _top_value([v for _, _, values in series for v in values if v is not None])

    def y(v: float) -> float:
        return log_y(v, top_value, TOP, bottom)

    return ((_catch_up_band(stats, xs, bottom) if labelled else "") + _y_grid(_log_ticks(top_value, y))
            + _method_line(stats, xs, bottom, method_changed, labelled)
            + "".join(_series_marks(c, v, xs, y) for _, c, v in series) + _end_labels(series, y)
            + _day_hits(stats, series, xs, bottom, ranked)
            + _x_labels(stats, xs, bottom)
            + f'<text class="axis-title" x="{LEFT}" y="{LINE_H - 2}">{_esc(axis_title)}</text>')


def render_line_chart(stats: List[dict], method_changed: str) -> str:
    series = [(n, c, [_value(s, k) for s in stats]) for k, n, c in SERIES]
    body = _log_lines(stats, series, method_changed, "Registration day · domains per day, log scale")
    desc = (f"Flagged, already public, candidate and later-flagged domains for each registration day from "
            f"{stats[0]['day']} to {stats[-1]['day']}. Exact numbers are in the table below.")
    return _svg("pilot-line", LINE_H, "Daily pilot counts", desc, body)


def _kinds_seen(stats: List[dict]) -> List[str]:
    seen = {k for s in stats for k, _ in kind_counts(s["kinds"])}
    return [k for k in KINDS if k in seen]


def render_kind_chart(stats: List[dict], method_changed: str) -> str:
    """每種風險類型一條線：當天標記數，沒有該類型的日子記 0（畫在底線）。"""
    per_day = [dict(kind_counts(s["kinds"])) for s in stats]
    series = [(kind_name(k), KIND_COLORS[k], [d.get(k, 0) for d in per_day]) for k in _kinds_seen(stats)]
    body = _log_lines(stats, series, method_changed, "Registration day · flags per risk type, log scale", labelled=False,
                      ranked=True)
    desc = (f"Flags of each risk type for each registration day from {stats[0]['day']} to {stats[-1]['day']}. "
            "Exact numbers are in the table below.")
    return _svg("pilot-kinds", LINE_H, "Flags by risk type", desc, body)


def render_charts(stats: List[dict], method_changed: str) -> str:
    """第 02 節表格上方的兩張圖；stats 與表格同一份（progress_page 的每日統計）。"""
    line_legend = _legend([(n, c) for _, n, c in SERIES])
    kind_legend = _legend([(kind_name(k), KIND_COLORS[k]) for k in _kinds_seen(stats)])
    return ("\n" + f'<figure class="chart">{line_legend}{render_line_chart(stats, method_changed)}'
            "<figcaption>Log scale, so the busiest day and single-digit days stay readable side by side. "
            "Hover a day for its values; the numbers at the right end of each line are totals for the whole period. Exact numbers are in the table below.</figcaption></figure>\n"
            f'<figure class="chart">{kind_legend}{render_kind_chart(stats, method_changed)}'
            "<figcaption>One line per risk type: that day's flags of that type, on the same log scale. Rare types are "
            "grouped as other. Hover a day to see every type flagged that day; the numbers at the right are totals."
            + (METHOD_CAPTION if has_days_before(stats, method_changed) else "") + "</figcaption></figure>\n")
