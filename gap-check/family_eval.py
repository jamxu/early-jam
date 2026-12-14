"""破口 4 回測：用訓練月份學到的詐騙命名家族，能抓到多少測試月份的新詐騙網域、誤擋多少。

用法：python3 family_eval.py
"""
from pathlib import Path
from typing import List, Set

from gapcheck.family import families, skeleton
from gapcheck.nrdeval import curve, recall_at_fpr, split_positives
from gapcheck.nrdscore import fit, score, split_name
from nrd_eval import NEG_ALT, NEG_TEST, NEG_TRAIN, OUT, TEST_FROM, keep_tlds, load_nrd, load_stopped

MIN_MEMBERS = (2, 5, 20)


def hit_rate(domains: List[str], fams: Set[str]) -> float:
    return sum(skeleton(d) in fams for d in domains) / max(len(domains), 1)


def union_line(pos_train, pos_test, neg_train, neg_test, fams) -> str:
    """名稱評分（誤擋率 ≤ 0.1% 門檻）與家族規則任一命中即標記。"""
    model = fit(pos_train, neg_train)
    p = recall_at_fpr(curve([score(d, model) for d in pos_test], [score(d, model) for d in neg_test]), 0.001)
    flag = lambda d: score(d, model) >= p[0] or skeleton(d) in fams
    rec = sum(map(flag, pos_test)) / len(pos_test)
    fpr = sum(map(flag, neg_test)) / len(neg_test)
    return f"名稱評分 + 家族（成員 ≥ 2）合併：抓到率 {rec:.1%}，誤擋率 {fpr:.3%}"


def main() -> None:
    pos_train, pos_test = split_positives(load_stopped(Path("out/stopped.csv")), TEST_FROM)
    stopped = set(pos_train) | set(pos_test)
    neg_train, neg_test = load_nrd(NEG_TRAIN, stopped), load_nrd(NEG_TEST, stopped)
    neg_alt = load_nrd(NEG_ALT, stopped)
    tlds = {split_name(d)[1] for d in neg_train}
    pos_train, pos_test = keep_tlds(pos_train, tlds), keep_tlds(pos_test, tlds)
    lines = [f"正樣本 訓練 {len(pos_train)} / 測試 {len(pos_test)}；負樣本 測試 {len(neg_test)}"]
    for m in MIN_MEMBERS:
        fams = families(pos_train, neg_train, m)
        lines.append(f"家族成員 ≥ {m}：{len(fams)} 個家族，抓到率 {hit_rate(pos_test, fams):.1%}，"
                     f"誤擋率 {hit_rate(neg_test, fams):.3%}（11/19：{hit_rate(neg_alt, fams):.3%}）")
    fams2 = families(pos_train, neg_train, 2)
    lines.append(union_line(pos_train, pos_test, neg_train, neg_test, fams2))
    top = sorted(fams2, key=lambda s: -sum(skeleton(d) == s for d in pos_test))[:15]
    lines.append("測試組命中最多的家族：" + ", ".join(top))
    (OUT / "family_summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
