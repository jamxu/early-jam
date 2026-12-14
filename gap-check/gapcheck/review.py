"""人工審核：讀 review-*.csv、回填 labels.csv 的 reviewed_by／reviewed_at、算精確率與 Wilson 95% 下限。

只有填了 reviewed_by 的列才算人工判定（AI 初判不算）。新格式用 review_verdict（risky／benign／unsure），
舊格式（review-early-*）用 review_risk_type：無風險的值算 benign，unsure 不算進分母，其他風險類型算 risky。
review_risk_type 是 RISK_TYPES 之一時，也是審核者修正後的類型（retyped() 換掉標記時的類型，
例如名稱規則標成 fraud 的賭博站、電子煙商店 illegal_goods），涵蓋缺口只算修正後仍是詐騙類的標記。
"""
import math
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

Row = Mapping[str, str]
VERDICTS = {"risky", "benign", "unsure"}
BENIGN = {"benign", "none", "ok", "safe", "false_positive", "無風險", "誤判"}
UNSURE = {"unsure", "unknown", "無法判斷"}
RISK_TYPES = {"phishing", "fraud", "shop_scam", "false_ad", "gambling", "adult", "illegal_goods"}
Z95 = 1.96


def _cell(row: Row, field: str) -> str:
    """欄位值去空白；欄位不存在或是 None（CSV 該列太短）時回空字串。"""
    return (row.get(field) or "").strip()


def flag_key(domain: str, detected_at: str) -> Tuple[str, str]:
    """審核與 labels 共用的比對鍵：網域小寫、兩者都去空白。"""
    return (domain or "").strip().lower(), (detected_at or "").strip()


def _old_verdict(risk_type: str) -> str:
    if not risk_type:
        return ""
    return "benign" if risk_type in BENIGN else "unsure" if risk_type in UNSURE else "risky"


def verdict_of(row: Row) -> str:
    """一列審核的判定；空白或無法辨識時回空字串。"""
    if "review_verdict" in row:
        v = _cell(row, "review_verdict").lower()
        return v if v in VERDICTS else ""
    return _old_verdict(_cell(row, "review_risk_type").lower())


def corrected_type(row: Row) -> str:
    """審核者修正的風險類型；空白或不在 RISK_TYPES 時回空字串（沿用標記時的類型）。"""
    t = _cell(row, "review_risk_type").lower()
    return t if t in RISK_TYPES else ""


def _review(r: Row, today: str) -> Optional[Dict[str, str]]:
    domain, detected = flag_key(r.get("domain"), r.get("detected_at"))
    v, by = verdict_of(r), _cell(r, "reviewed_by")
    if not (domain and detected and v and by):
        return None
    return {"domain": domain, "detected_at": detected, "verdict": v, "reviewed_by": by,
            "reviewed_at": _cell(r, "reviewed_at") or today, "risk_type": corrected_type(r)}


def human_reviews(rows: Iterable[Row], today: str = "") -> List[Dict[str, str]]:
    """有審核者、有合法判定的列；同一筆標記審過多次時留最後一次（檔名排序在後者）。"""
    out: Dict[Tuple[str, str], Dict[str, str]] = {}
    for r in rows:
        review = _review(r, today)
        if review:
            out[(review["domain"], review["detected_at"])] = review
    return list(out.values())


def _reviewer(review: Optional[Row], label: Row, today: str) -> Dict[str, str]:
    """審核檔沒寫日期時，同一位審核者已回填過的日期保留，避免每天重跑就改成當天。"""
    if not review:
        return {}
    kept = label.get("reviewed_at", "") if label.get("reviewed_by") == review["reviewed_by"] else ""
    return {"reviewed_by": review["reviewed_by"], "reviewed_at": review["reviewed_at"] or kept or today}


def _keys(labels: Iterable[Row]) -> set:
    return {flag_key(l.get("domain"), l.get("detected_at")) for l in labels}


def flagged_reviews(labels: Iterable[Row], reviews: Iterable[Row]) -> List[Row]:
    """只留審核的是我們標記過的網域（網域＋標記日相符）的列，精確率只算這些。"""
    keys = _keys(labels)
    return [r for r in reviews if (r["domain"], r["detected_at"]) in keys]


def backfill(labels: List[Row], reviews: List[Row], today: str = "") -> Tuple[List[Dict[str, str]], List[str]]:
    """(回填後的新 labels, 在 labels 找不到的審核網域)；以網域＋標記日比對，不改輸入。
    reviews 要用 human_reviews(rows) 不帶 today 產生，沒寫日期的審核才能沿用已回填的日期。"""
    by_key = {(r["domain"], r["detected_at"]): r for r in reviews}
    out = [{**l, **_reviewer(by_key.get(flag_key(l.get("domain"), l.get("detected_at"))), l, today)} for l in labels]
    found = _keys(labels)
    return out, [r["domain"] for r in reviews if (r["domain"], r["detected_at"]) not in found]


def retyped(labels: Iterable[Row], reviews: Iterable[Row]) -> List[Dict[str, str]]:
    """標記換成審核者修正後的類型（新列，不改輸入）；以網域＋標記日比對，沒有修正的照舊。"""
    fixed = {flag_key(r["domain"], r["detected_at"]): r.get("risk_type") for r in reviews}
    return [{**l, "risk_type": fixed.get(flag_key(l.get("domain"), l.get("detected_at"))) or l.get("risk_type", "")}
            for l in labels]


def corrected_labels(labels: List[Row], reviews: Optional[Iterable[Row]]) -> List[Row]:
    """標記換成人工審核（human_reviews 的輸出）修正後的類型；審核檔讀不了（None）時照標記時的類型。"""
    return list(labels) if reviews is None else retyped(labels, flagged_reviews(labels, reviews))


def wilson_lower(k: int, n: int, z: float = Z95) -> float:
    """二項比例 k/n 的 Wilson score 信賴區間下限。"""
    p, z2 = k / n, z * z
    centre = p + z2 / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return max(0.0, (centre - margin) / (1 + z2 / n))


def precision(reviews: Iterable[Row]) -> dict:
    """{"n": risky+benign, "risky", "unsure", "precision", "lower"}；n 為 0 時後兩者為 None。"""
    verdicts = [r["verdict"] for r in reviews]
    risky, n = verdicts.count("risky"), verdicts.count("risky") + verdicts.count("benign")
    return {"n": n, "risky": risky, "unsure": verdicts.count("unsure"),
            "precision": risky / n if n else None, "lower": wilson_lower(risky, n) if n else None}
