"""進度頁頂端「目前的答案」與第 05 節前四列：由每日試辦資料重算，和第 04 節同一份數字。

回答「Jam 是否勝過 ISP DNS＋Safe Browsing」，分成三件事：比 Safe Browsing 早（主張）、涵蓋較廣、精確度。
"""
import html
from collections import Counter
from typing import Dict, Iterable, List

from gapcheck.comparators import month_name
from gapcheck.pilotchart import kind_name
from gapcheck.review import wilson_lower

MIN_SAMPLE = 30  # 樣本數未達此數前只公開數字、不和目標比較
LEAD_TARGET_DAYS = 7  # 白皮書 §23.3
SB_TARGET_SHARE = 0.30
PRECISION_SAMPLE = 50
PRECISION_TARGET = 0.70  # 以 Wilson 95% 下限和目標比較
AIMED = ("phishing", "fraud", "shop_scam")  # Jam 主要想提早抓到的詐騙類型
DAY_CAP = 70_000
CLAIM_TYPES = ("Phishing", "Fraud and scam shops")  # 只有這兩類達標才算主張成立；賭博色情不算

# 來源代號 → 讀者看得懂的名稱；沒列到的原樣顯示
SOURCE_NAMES = {"isp": "Taiwan ISP DNS", "safebrowsing": "Safe Browsing", "tw165": "Taiwan 165",
                "tw165-invest": "Taiwan 165", "cert-pl": "CERT Polska", "phishing-database": "Phishing Database",
                "destroylist": "destroylist", "hkma-fraud": "HKMA", "ofac-sdn": "OFAC", "ftc-dnc": "FTC"}


def sources(by_source: Dict[str, int]) -> str:
    """「2 CERT Polska, 1 Taiwan ISP DNS」：依筆數排序的最早公開來源。"""
    ranked = sorted(by_source.items(), key=lambda kv: (-kv[1], kv[0]))
    return ", ".join(f"{n} {SOURCE_NAMES.get(s, s)}" for s, n in ranked)


def _is_public(r: dict) -> bool:
    return r["public_at_detection"] == "true"


def coverage(labels: List[dict], reviews: Iterable[dict], since: str) -> dict:
    """改方法（須有網站證據）後的標記：總數、執行天數、標記當下尚未公開的筆數與類型、人工判定、釣魚已公開比例。"""
    rows = [r for r in labels if r["detected_at"] >= since]
    open_rows = [r for r in rows if not _is_public(r)]
    keys = {(r["domain"], r["detected_at"]) for r in open_rows}
    phishing = [r for r in rows if r["risk_type"] == "phishing"]
    return {"total": len(rows), "days": len({r["detected_at"] for r in rows}), "open": len(open_rows),
            "kinds": Counter(r["risk_type"] for r in open_rows),
            "aimed": sum(r["risk_type"] in AIMED for r in open_rows),
            "verdicts": Counter(v["verdict"] for v in reviews if (v["domain"], v["detected_at"]) in keys),
            "phishing": (sum(map(_is_public, phishing)), len(phishing))}


def _compared(g: dict) -> int:
    return g["before"] + len(g["later"])


def _met_target(groups: List[dict], lead: dict) -> str:
    """達標的類型名稱（Jam 主要想提早抓的類型，比對照名單早的比例達標）、"lead"（領先天數中位數達標）或空字串。"""
    met = [g["type"] for g in groups if g["type"] in CLAIM_TYPES
           and _compared(g) >= MIN_SAMPLE and len(g["later"]) / _compared(g) >= SB_TARGET_SHARE]
    if met:
        return met[0]
    return "lead" if lead["n"] >= MIN_SAMPLE and lead["median"] >= LEAD_TARGET_DAYS else ""


def _earlier(groups: List[dict], lead: dict) -> str:
    if _met_target(groups, lead):
        return "Yes"
    return "Early signs" if any(g["later"] for g in groups) or (lead["n"] and lead["median"] > 0) else "Not yet"


def _coverage_verdict(c: dict) -> str:
    if not c["total"]:
        return "Collecting"
    if not c["open"]:
        return "No"
    return "Yes" if 2 * c["aimed"] >= c["open"] else "Partly"


def _precision_verdict(p: dict) -> str:
    if p["n"] < PRECISION_SAMPLE:
        return "Collecting"
    return "Met" if p["lower"] >= PRECISION_TARGET else "Below target"


def verdicts(groups: List[dict], lead: dict, prec: dict, c: dict) -> Dict[str, str]:
    return {"earlier": _earlier(groups, lead), "coverage": _coverage_verdict(c), "precision": _precision_verdict(prec)}


def _group_clause(g: dict) -> str:
    """每類一句：等名單更新、名單從未擋過、名單比較早，或 Jam 比較早幾筆。"""
    if g.get("waiting") and not _compared(g):
        return f'{g["type"]}: waiting for {g["comparator"]}\'s next list (latest covers {month_name(g["latest"])})'
    if not _compared(g):
        return (f'{g["type"]}: {g["comparator"]} has not blocked any of JamBrowser\'s {g["flags"]} flags, '
                "so these count as coverage, not as earlier")
    if not g["later"]:
        return f'{g["type"]}: {g["comparator"]} had all {_compared(g)} before JamBrowser'
    return f'{g["type"]}: JamBrowser was first on {len(g["later"])} of {_compared(g)} against {g["comparator"]}'


def _earlier_text(verdict: str, groups: List[dict], lead: dict) -> str:
    clauses = [_group_clause(g) for g in groups if g["flags"]]
    marked = ". ".join(clauses) + "." if clauses else "JamBrowser has no flags of the compared types yet."
    met = _met_target(groups, lead)
    target = "the median lead target" if met == "lead" else f"the {SB_TARGET_SHARE:.0%} share target for {met.lower()}"
    tail = {"Yes": f"It now meets {target} in section 04.",
            "Early signs": "There are first signs, but no target is met yet.",
            "Not yet": "Not shown yet."}[verdict] + " Speed is tracked, not JamBrowser's main claim."
    if verdict != "Yes" and any(g.get("waiting") for g in groups if g["type"] in CLAIM_TYPES):
        tail += " The scam types get their first real test when that list comes out."
    return f"{marked} {tail}"


def _other_kinds(c: dict) -> str:
    names = [kind_name(k) for k, _ in c["kinds"].most_common() if k not in AIMED][:2]
    return " and ".join(names)


def _coverage_text(verdict: str, c: dict) -> str:
    if verdict == "Collecting":
        return "No flags with site evidence yet, so coverage cannot be compared."
    if verdict == "No":
        return "Since site evidence became required, every flag was already blocked or listed when JamBrowser flagged it."
    head = (f"Since site evidence became required, {c['open']} of JamBrowser's {c['total']} flags were sites that "
            f"Safe Browsing, ISP DNS and 165 did not block yet")
    claim = (" This is JamBrowser's main claim; section 04 tests it on confirmed scams still unblocked "
             "30 days after JamBrowser flagged them.")
    if verdict == "Yes":
        return f"{head}; {c['aimed']} of these are phishing, fraud or scam shops.{claim}"
    return (f"{head}, but only {c['aimed']} of these are phishing, fraud or scam shops, the scams JamBrowser aims to "
            f"catch; the rest are mostly {_other_kinds(c)} sites.{claim}")


def _precision_text(verdict: str, p: dict) -> str:
    if not p["n"]:
        return "No flag has been reviewed by a person yet."
    seen = f"People confirmed {p['risky']} of {p['n']} reviewed flags as risky ({p['precision']:.0%})"
    return seen + {"Met": f"; even the 95% lower bound, {p['lower']:.0%}, clears the {PRECISION_TARGET:.0%} target.",
                   "Below target": f"; the 95% lower bound, {p['lower']:.0%}, is below the {PRECISION_TARGET:.0%} target.",
                   "Collecting": f" so far; the target is checked once {PRECISION_SAMPLE} are reviewed."}[verdict]


def _figure(cls: str, verdict: str, title: str, text: str) -> str:
    return (f'        <div class="{cls}"><b>{html.escape(verdict)}</b><p><strong>{title}.</strong> '
            f"{html.escape(text, quote=False)}</p></div>\n")


def render_answer(groups: List[dict], lead: dict, prec: dict, c: dict, as_of: str) -> str:
    """頂端三格結論；第一格是主張（涵蓋較廣，2026-12-08 起），未達成時用琥珀色；比名單早只追蹤、不當主張。"""
    v = verdicts(groups, lead, prec, c)
    lead_cls = "figure lead" if v["coverage"] == "Yes" else "figure lead open"
    return ('\n        <p class="sub">JamBrowser aims to warn about scams that today\'s defenses do not block, not to '
            f"race them on the ones they do. Status on {as_of}; the numbers behind it are in sections 04 and 05.</p>\n"
            '      </div>\n      <div class="figures">\n'
            + _figure(lead_cls, v["coverage"], "Wider coverage", _coverage_text(v["coverage"], c))
            + _figure("figure", v["earlier"], "Earlier than the list for each type",
                      _earlier_text(v["earlier"], groups, lead))
            + _figure("figure", v["precision"], "Precision", _precision_text(v["precision"], prec))
            + "      ")


def _row(finding: str, number: str, meaning: str) -> str:
    return (f'            <tr><td>{finding}</td><td class="num">{number}</td>'
            f"<td>{html.escape(meaning, quote=False)}</td></tr>\n")


def _review_text(c: dict) -> str:
    v, done = c["verdicts"], sum(c["verdicts"].values())
    if not done:
        return "None has been reviewed by a person yet."
    parts = [f"{v[k]} {name}" for k, name in (("risky", "risky"), ("benign", "not risky"), ("unsure", "unsure")) if v[k]]
    who = f"A person reviewed all {done}" if done == c["open"] else f"A person has reviewed {done} of them"
    return f"{who}: {', '.join(parts)}." + _open_precision(v)


def _open_precision(v: Counter) -> str:
    """尚未公開組自己的精確率與 Wilson 下限；已公開的標記本來就好判斷，不能撐起額外價值。"""
    n = v["risky"] + v["benign"]
    if not n:
        return ""
    return (f" Precision on these: {v['risky'] / n:.0%}, 95% lower bound "
            f"{wilson_lower(v['risky'], n):.0%} ({v['risky']} of {n}).")


def _open_row(c: dict) -> str:
    kinds = ", ".join(f"{n} {kind_name(k)}" for k, n in c["kinds"].most_common())
    meaning = (f"Wider coverage, not earlier detection: {kinds or 'none'}. Safe Browsing only covers phishing, "
               "malware and unwanted software, so these show what JamBrowser covers that it does not, not that JamBrowser is "
               f"faster. Phishing, fraud and scam shops, the scams JamBrowser aims to catch: {c['aimed']}. "
               + _review_text(c))
    return _row("Flagged by JamBrowser while neither Safe Browsing nor Taiwan ISP DNS blocked them",
                f"{c['open']} of {c['total']}", meaning)


def _phishing_row(c: dict) -> str:
    public, total = c["phishing"]
    if not total:
        meaning = "No phishing flags in this period."
    elif public == total:
        meaning = "None of these is a lead. No sign yet of catching phishing before the browser does."
    else:
        meaning = (f"{total - public} were not yet public when flagged; they are re-checked daily and count "
                   "toward the lead in section 04.")
    return _row("Phishing flags already public when JamBrowser flagged them", f"{public} of {total}", meaning)


def _lead_row(lead: dict) -> str:
    if not lead["n"]:
        return _row("Flags later added to a public list", "0", "None yet, so there is no lead to show.")
    small = " Too few to show a lead;" if lead["n"] < MIN_SAMPLE else ""
    meaning = (f"First picked up by {sources(lead['by_source'])}, with a median lead of {lead['median']:g} days."
               f"{small} section 04 compares it with the target.")
    return _row("Flags later added to a public list", str(lead["n"]), meaning)


def render_findings_rows(c: dict, lead: dict) -> str:
    """第 05 節前四列：每日標記量、未被擋的標記（涵蓋）、已公開的釣魚、之後被收錄（領先）。"""
    per_day = c["total"] / c["days"] if c["days"] else 0
    first = _row("Flags with site evidence", f"{c['total']} in {c['days']} days",
                 f"About {per_day:.0f} a day from roughly {DAY_CAP:,} new names.")
    return "\n" + first + _open_row(c) + _phishing_row(c) + _lead_row(lead) + "            "
