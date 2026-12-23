"""替每日可疑新註冊網域貼風險標籤：名稱、Safe Browsing、DNS，以及首頁 HTML 文字（第二階段）。"""
import re
from typing import AbstractSet, Dict, List, Optional, Sequence, Tuple

from gapcheck.nrdscore import BRAND_TOKENS, split_name
from gapcheck.pagecheck import PageHit

LABEL_FIELDS = ["domain", "risk_type", "impersonates", "source", "confidence", "evidence",
                "detected_at", "public_at_detection", "reviewed_by", "reviewed_at"]

# 長且不易出現在一般英文字裡的字用子字串比對，短字只比對整個詞（避免 betterhealth、essex）
GAMBLING_SUBSTRINGS = ("casino", "togel", "gacor", "sbobet", "baccarat", "poker")
GAMBLING_TOKENS = {"toto", "bet", "slot", "slots", "judi"}
ADULT_SUBSTRINGS = ("bokep", "porn", "hentai")
ADULT_TOKENS = {"sex", "sexy", "xxx", "jav"}

# nrdscore 的品牌關鍵字 → 165「網站性質」；比對方式（子字串／整詞）與 nrdscore 相同
GOV, SHIP, FIN, SHOP = "政府機構與國營事業", "運輸倉儲", "金融保險", "電子商務"
IMPERSONATION = {
    "myship": SHIP, "ibon": SHIP, "familymart": SHIP, "hilife": SHIP, "okmart": SHIP, "711": SHIP,
    "fetc": GOV, "etag": GOV, "shopee": SHOP, "momo": SHOP, "pchome": SHOP,
    "ezpay": FIN, "jkos": FIN, "twpay": FIN, "cathay": FIN, "ctbc": FIN, "esun": FIN, "fubon": FIN,
    "taishin": FIN, "chunghwa": "電信業", "line": "資訊服務",
    "post": SHIP, "hct": SHIP, "tcat": SHIP, "ups": SHIP, "tax": GOV, "nhi": GOV, "moi": GOV, "mof": GOV,
    "gov": GOV,
}
NO_IMPERSONATION = {"gambling", "adult"}  # 名稱裡的品牌字（如泰國博弈站的 711）只是巧合
FRAUD_FEATURES = {"brand", "com_tw_imitation", "tw_token", "gov"}
SB_TYPES = (("SOCIAL_ENGINEERING", "phishing"), ("MALWARE", "malware"),
            ("UNWANTED_SOFTWARE", "malware"), ("POTENTIALLY_HARMFUL_APPLICATION", "malware"))
Label = Tuple[str, str, str]  # (risk_type, source, confidence)


def _label(domain: str) -> str:
    return split_name(domain.lower())[0]


def _tokens(label: str) -> set:
    return set(t for t in re.split(r"[^a-z]+", label) if t)


def _hits(label: str, substrings, tokens) -> bool:
    return any(s in label for s in substrings) or bool(_tokens(label) & tokens)


def content_type(domain: str) -> Optional[str]:
    """名稱關鍵字判斷 gambling／adult；不比對頂級網域（如 .bet）。"""
    label = _label(domain)
    if _hits(label, GAMBLING_SUBSTRINGS, GAMBLING_TOKENS):
        return "gambling"
    return "adult" if _hits(label, ADULT_SUBSTRINGS, ADULT_TOKENS) else None


def _brand_hit(keyword: str, label: str) -> bool:
    if keyword == "711":
        return any("711" in d for d in re.findall(r"\d+", label))
    return keyword in _tokens(label) if keyword in BRAND_TOKENS else keyword in label


def impersonates(domain: str) -> Optional[Tuple[str, str]]:
    """第一個命中的品牌關鍵字與其 165 網站性質。"""
    label = _label(domain)
    return next(((k, c) for k, c in IMPERSONATION.items() if _brand_hit(k, label)), None)


def sb_type(threats: AbstractSet[str]) -> Optional[str]:
    return next((t for sb, t in SB_TYPES if sb in threats), None)


def label(domain: str, feats: AbstractSet[str], threats: AbstractSet[str],
          page: Optional[PageHit] = None, signals: Sequence[str] = ()) -> Optional[Label]:
    """優先序：Safe Browsing > 網頁內容 > 名稱關鍵字 > 名稱評分的詐騙特徵。

    名稱規則必須搭配首頁至少一個可疑訊號（pagecheck.page_signals）；沒有網站證據回傳 None（只是候選）。
    """
    if sb_type(threats):
        return sb_type(threats), "safebrowsing", "high"
    if page:
        return page[0], "page", "low" if page[0] == "gore" else "medium"
    if not signals:
        return None
    if content_type(domain):
        return content_type(domain), "keyword", "medium"
    return ("fraud", "nrdscore", "medium") if feats & FRAUD_FEATURES else None


def is_public(threats: AbstractSet[str], dns: str, in_stopped: bool) -> bool:
    return bool(threats) or dns == "isp_blocked" or in_stopped


def _evidence(domain: str, score: float, feats, threats, dns: str, in_stopped: bool,
              page: Optional[PageHit], signals: Sequence[str], cand_since: str, hit_url: str, ua: str,
              words: Sequence[str] = ()) -> str:
    brand = impersonates(domain)
    parts = [f"score={score:.2f}"] + ([f"cand={cand_since}"] if cand_since else [])
    parts += [f"brand={brand[0]}"] if brand else []
    parts += ["page=" + "|".join(page[1])] if page else []
    parts += [f"page_url={hit_url}"] if page and hit_url else []
    parts += ["signals=" + "|".join(signals)] if signals else []
    parts += ["words=" + "|".join(words)] if words else []
    parts += [f"ua={ua}"] if ua else []
    parts += ["feats=" + "|".join(sorted(feats)), "sb=" + ("|".join(sorted(threats)) or "none"),
              f"dns={dns}", f"stopped={'yes' if in_stopped else 'no'}"]
    return "; ".join(parts)


def make_row(domain: str, score: float, feats: AbstractSet[str], threats: AbstractSet[str],
             dns: str, in_stopped: bool, detected_at: str, page: Optional[PageHit] = None,
             signals: Sequence[str] = (), cand_since: str = "", hit_url: str = "",
             ua: str = "", signal_words: Sequence[str] = ()) -> Optional[Dict[str, str]]:
    """沒有網站證據回傳 None；cand_since 是先列為候選、之後才出現證據的日期；hit_url 是命中的子頁面；
    ua 是證據來自的非預設 UA（"mobile"）；signal_words 是可疑訊號命中的詞與頁面（只記錄，不影響判定）。"""
    found = label(domain, feats, threats, page, signals)
    if not found:
        return None
    risk, source, conf = found
    brand = None if risk in NO_IMPERSONATION else impersonates(domain)
    values: List[str] = [domain, risk, brand[1] if brand else "", source, conf,
                         _evidence(domain, score, feats, threats, dns, in_stopped, page, signals, cand_since, hit_url, ua,
                                   signal_words), detected_at,
                         str(is_public(threats, dns, in_stopped)).lower(), "", ""]
    return dict(zip(LABEL_FIELDS, values))
