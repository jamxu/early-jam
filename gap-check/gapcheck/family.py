"""詐騙網域家族：把命名模式抽象成骨架（例如 tw-xit.shop → tw-a3.shop）。

節點確認家族中一個成員後，同骨架的新註冊網域即可標記，不必等政府逐一列入。
"""
import re
from collections import Counter
from typing import Iterable, Set

from gapcheck.nrdscore import BRAND_SUBSTRINGS, BRAND_TOKENS, TW_TOKENS, split_name

KEEP_TOKENS = TW_TOKENS | BRAND_TOKENS | {"com", "gov", "711"}
TOKEN = re.compile(r"[a-z]+|\d+|[^a-z\d]+")


def _abstract(token: str) -> str:
    if token in KEEP_TOKENS or any(b in token for b in BRAND_SUBSTRINGS):
        return token
    if token.isdigit():
        return "d%d" % len(token)
    return "a%d" % len(token) if token.isalpha() else token


def skeleton(domain: str) -> str:
    label, tld = split_name(domain.lower())
    return "".join(_abstract(t) for t in TOKEN.findall(label)) + "." + tld


def families(positives: Iterable[str], negatives: Iterable[str], min_members: int) -> Set[str]:
    """成員數 >= min_members，且在正常網域中一次都沒出現過的骨架。"""
    counts = Counter(skeleton(d) for d in positives)
    banned = {skeleton(d) for d in negatives}
    return {s for s, n in counts.items() if n >= min_members and s not in banned}
