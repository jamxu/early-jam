"""只用註冊當天就拿得到的資訊（網域名稱、頂級網域）替網域評分。

每條規則都是可解釋的二元特徵；權重是訓練組裡「詐騙 vs 正常」出現比例的對數勝算，
不手調、不碰測試組。分數 = 命中特徵的權重總和。
"""
import math
import re
from collections import Counter
from typing import Dict, Iterable, List, Set, Tuple

from gapcheck.rdap import SECOND_LEVEL_SUFFIXES

Model = Dict[str, float]

# 台灣品牌、支付、物流、政府服務；夠長、不易誤中一般英文字的才用子字串比對
BRAND_SUBSTRINGS = (
    "myship", "ibon", "fetc", "etag", "shopee", "momo", "pchome", "ezpay", "jkos", "twpay",
    "cathay", "ctbc", "esun", "fubon", "taishin", "familymart", "hilife", "okmart", "chunghwa",
)
BRAND_TOKENS = {"line", "post", "tax", "nhi", "moi", "mof", "hct", "tcat", "ups"}
TW_TOKENS = {"tw", "twn", "taiwan"}
COM_TW_PATTERNS = ("com-tw", "comtw", "gov-tw", "govtw")
CONSONANTS = re.compile(r"[bcdfghjklmnpqrstvwxz]{4,}")


def split_name(domain: str) -> Tuple[str, str]:
    labels = domain.split(".")
    size = 2 if ".".join(labels[-2:]) in SECOND_LEVEL_SUFFIXES else 1
    return ".".join(labels[:-size]), ".".join(labels[-size:])


def _alpha_tokens(label: str) -> Set[str]:
    return set(t for t in re.split(r"[^a-z]+", label) if t)


def _digit_tokens(label: str) -> List[str]:
    return re.findall(r"\d+", label)


def _length_bucket(label: str) -> str:
    n = len(label)
    if n <= 6:
        return "len<=6"
    return "len7-10" if n <= 10 else ("len11-15" if n <= 15 else "len>=16")


def _keyword_features(label: str) -> Set[str]:
    tokens = _alpha_tokens(label)
    found = set()
    if tokens & TW_TOKENS or "taiwan" in label:
        found.add("tw_token")
    if any(b in label for b in BRAND_SUBSTRINGS) or tokens & BRAND_TOKENS \
            or any("711" in d for d in _digit_tokens(label)):
        found.add("brand")
    if "gov" in label:
        found.add("gov")
    if any(p in label for p in COM_TW_PATTERNS):
        found.add("com_tw_imitation")
    return found


def _shape_features(label: str) -> Set[str]:
    found = {_length_bucket(label)}
    hyphens = label.count("-")
    if hyphens >= 1:
        found.add("hyphen")
    if hyphens >= 2:
        found.add("hyphen2")
    has_digit, has_alpha = bool(re.search(r"\d", label)), bool(re.search(r"[a-z]", label))
    if has_digit and has_alpha:
        found.add("letter_digit_mix")
    if has_digit and not has_alpha:
        found.add("all_digits")
    if CONSONANTS.search(label):
        found.add("consonant_run4")
    return found


def features(domain: str) -> Set[str]:
    label, tld = split_name(domain.lower())
    return {"tld=" + tld} | _keyword_features(label) | _shape_features(label)


def _counts(domains: Iterable[str]) -> Tuple[Counter, int]:
    c, n = Counter(), 0
    for d in domains:
        c.update(features(d))
        n += 1
    return c, n


def fit(positives: Iterable[str], negatives: Iterable[str]) -> Model:
    """每個特徵的權重 = log(詐騙出現率 / 正常出現率)，加一平滑。"""
    pc, pn = _counts(positives)
    nc, nn = _counts(negatives)
    return {f: math.log((pc[f] + 1) / (pn + 2)) - math.log((nc[f] + 1) / (nn + 2))
            for f in set(pc) | set(nc)}


def score(domain: str, model: Model) -> float:
    return sum(model.get(f, 0.0) for f in features(domain))


def explain(domain: str, model: Model) -> List[Tuple[str, float]]:
    parts = [(f, model.get(f, 0.0)) for f in features(domain)]
    return sorted(parts, key=lambda p: -abs(p[1]))
