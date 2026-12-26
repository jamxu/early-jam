"""第二階段：用首頁 HTML 文字（不執行 JavaScript）判斷品牌釣魚、一頁式電商、廣告不實、博弈、色情。"""
import html as htmllib
import json
import re
from pathlib import Path
from types import MappingProxyType
from typing import List, Mapping, NamedTuple, Optional, Sequence, Tuple
from urllib.parse import urldefrag, urljoin, urlsplit

PageHit = Tuple[str, List[str]]  # (risk_type, 命中的特徵)


class PageEvidence(NamedTuple):
    hit: Optional[PageHit]
    has_content: bool  # 首頁有實際內容（不是停放頁、到期頁、備案攔截頁或空白頁）
    signals: List[str]  # 可疑訊號類別（見 page_signals）；名稱規則需要至少一個才標記
    hit_url: str = ""  # 頁面規則命中在子頁面時的網址；命中首頁時為空
    ua: str = ""  # "mobile"：證據來自手機 UA 抓到的版本（預設 UA 沒看到）
    signal_words: Tuple[str, ...] = ()  # 可疑訊號命中的詞與頁面路徑（"彩票@/game"），審核時看是哪個詞觸發


NO_PAGE = PageEvidence(None, False, [])  # 沒連上或沒抓到首頁


# 一頁式電商：至少命中 2 類特徵，其中一類必須是貨到付款（LINE、立即購買、限時在一般商店也很常見）
SHOP_SIGNALS = {
    "cod": ("貨到付款", "取貨付款", "貨到付現"),
    "urgency": ("限時", "倒數", "搶購", "下殺", "庫存僅剩", "最後一天"),
    "order": ("立即購買", "立即訂購", "馬上訂購", "立即搶購", "我要訂購"),
    "line": ("加line", "line客服", "line.me"),
}
SHOP_MIN = 2
SHOP_REQUIRED = "cod"
SUBPAGE_SHOP_MIN = 3  # 子頁面（購物須知、聯絡我們）本來就常寫付款與聯絡方式
# 電子煙、加熱菸：一頁式電商命中且有 2 個以上這類詞時改判違禁品（2026-12-26，已審 22 筆電子煙站都改判、真詐騙 0 筆受影響）
VAPE_TERMS = ("電子煙", "電子菸", "煙彈", "菸彈", "加熱菸", "加熱煙", "霧化彈", "悅刻", "relx")
VAPE_MIN = 2
# 否定說法（「不提供貨到付款」）與檢舉選項（「pornographic materials」）比對前先移除
NEGATED = re.compile(r"(不提供|不接受|不支援|不支持|暫不提供|沒有|没有|無法)(貨到付款|取貨付款|貨到付現)|pornograph")
# 廣告不實：療效誇大用語，至少 2 個
AD_CLAIMS = ("根治", "100%有效", "百分百有效", "天見效", "無副作用", "永不復發", "醫師推薦", "藥到病除", "立即見效",
             "威而鋼", "犀利士", "必利勁")  # 處方藥網路販售也歸廣告不實
AD_MIN = 2
# 博弈、色情：只用不易出現在一般網頁的詞（不用 slot、poker、成人、污 這類常見字）
PAGE_GAMBLING = ("สล็อต", "คาสิโน", "บาคาร่า", "老虎机", "老虎機", "百家乐", "百家樂", "娱乐城", "娛樂城",
                 "真人荷官", "casino", "kiss918", "togel", "sbobet", "baccarat", "gacor", "maxwin",
                 "ক্যাসিনো", "বেটিং")
# 新聞、體育頁常見（廣告、標題）：單獨出現時需再命中一個博弈詞
GAMBLING_WEAK = ("casino", "baccarat")
GAMBLING_MIN_WEAK = 2
PAGE_ADULT = ("色情", "无码", "無碼", "黄片", "黃片", "av女优", "av女優", "18禁", "成人影片", "成人视频",
              "成人直播", "裸聊", "porn", "hentai", "bokep")
# 無效頁面：去空白、轉小寫後比對（含連結網址）；一律不算證據。清單與 shared/fingerprint.js 共用
_PLACEHOLDER_FILE = Path(__file__).resolve().parents[2] / "shared" / "placeholder-signs.json"
PLACEHOLDER_SIGNS = tuple(json.loads(_PLACEHOLDER_FILE.read_text(encoding="utf-8"))["signs"])
# 弱訊號：單獨不足以標記，搭配名稱規則（冒用品牌、博弈色情關鍵字）才標記
SIGNAL_TERMS = {
    "counterfeit": ("復刻", "高仿", "精仿", "a貨"),
    "investment": ("自選股", "飆股", "帶單", "投資群", "保證獲利", "穩賺"),
    "gambling": ("彩票", "扑克", "撲克", "娱乐平台", "娛樂平台", "免充值", "slots", "aposte"),
    "adult": ("直播聚合", "好色"),
}
ASSET_EXT = (".css", ".js", ".json", ".xml", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico",
             ".pdf", ".zip", ".apk", ".mp4", ".mp3", ".woff", ".woff2", ".ttf")
BLOB = re.compile(r"[A-Za-z0-9+/=]{40,}")  # base64 等編碼字串，避免 porn 之類短字誤中
APK_SPLIT = re.compile(r"[\"'\s<>()]+")  # 先切開再比對副檔名，避免長字串回溯
APK = re.compile(r"\.apk(?:[?#]|$)", re.I)  # 台灣詐騙常誘導安裝假投資、假物流、假警政 App
WORD_PATH_MAX = 40  # 證據裡每個命中詞附的頁面路徑長度上限
MIN_CONTENT_CHARS = 20  # 可見文字少於此數（去空白後）視為空白頁；只靠 JavaScript 產生內容的首頁也算
# script、style、noscript 區塊（含內容）不算頁面文字；沒有結尾的區塊保留原樣
BLOCK_OPEN = re.compile(r"<(script|style|noscript)\b", re.I)
BLOCK_CLOSE = {n: re.compile(rf"</{n}\s*>", re.I) for n in ("script", "style", "noscript")}
TAG = re.compile(r"<[^>]+>")
# 站外連結：以 <a、</a 切段，只在段內找標籤結尾，維持線性；網址自行解析，與 shared/pagecheck.js 結果一致
ANCHOR = re.compile(r"<(/?)a(?=[\t\n\f\r >/])", re.I | re.A)
HREF = re.compile(r"""[\t\n\f\r ]href[\t\n\f\r ]*=[\t\n\f\r ]*(?:"([^"]*)"|'([^']*)'|([^\t\n\f\r >]+))""", re.I | re.A)
ABSOLUTE = re.compile(r" *(?:https?:)?[/\\]{2,}([^/\\?# ]*)", re.I | re.A)
# 只解 shared/pagecheck.js 也認得的實體，兩邊判斷才會相同；認不得的網址算站內
ENTITY = re.compile(r"&(?:#[xX][0-9a-fA-F]+|#[0-9]+|amp|lt|gt|quot|apos|nbsp);")


def decode(data: bytes, charset: Optional[str]) -> str:
    try:
        return data.decode(charset or "utf-8", errors="replace")
    except LookupError:  # 不存在，或不是文字編碼（rot13、base64）
        return data.decode("utf-8", errors="replace")


def drop_blocks(html: str) -> str:
    """去掉 script、style、noscript 區塊。逐一往後找結尾；某類找不到結尾就不再找，避免二次方變慢。"""
    out, pos, unclosed = [], 0, set()
    for m in BLOCK_OPEN.finditer(html):
        name = m.group(1).lower()
        end = None if m.start() < pos or name in unclosed else BLOCK_CLOSE[name].search(html, m.end())
        if end:
            out += [html[pos:m.start()], " "]
            pos = end.end()
        elif m.start() >= pos:
            unclosed.add(name)
    return "".join(out + [html[pos:]])


def strip_tags(html: str) -> str:
    """最後一個 > 之後的 < 都配對不到，只比對到那裡：大量沒有 > 的 < 不會每個都掃到頁尾。"""
    end = html.rfind(">") + 1
    return TAG.sub(" ", html[:end]) + html[end:]


def html_text(html: str) -> str:
    text = strip_tags(drop_blocks(html))
    return " ".join(htmllib.unescape(text).split())


def _compact(html: str) -> str:
    """去空白、轉小寫；連結網址（如 line.me）也算進去。"""
    links = " ".join(re.findall(r'href=["\']([^"\']+)', drop_blocks(html), re.I))
    text = re.sub(r"\s+", "", BLOB.sub(" ", html_text(html)).lower() + links.lower())
    return NEGATED.sub("", text)


def is_placeholder(html: str) -> bool:
    if len(re.sub(r"\s+", "", html_text(html))) < MIN_CONTENT_CHARS:
        return True
    text = _compact(html)
    return any(sign in text for sign in PLACEHOLDER_SIGNS)


def _shop(text: str) -> List[str]:
    return sorted(k for k, words in SHOP_SIGNALS.items() if any(w in text for w in words))


def _found(words, text: str) -> List[str]:
    return sorted(w for w in words if w in text)


def _gambling(text: str) -> List[str]:
    hits = _found(PAGE_GAMBLING, text)
    specific = any(w not in GAMBLING_WEAK for w in hits)
    return hits if specific or len(hits) >= GAMBLING_MIN_WEAK else []


def _link_host(href: str) -> str:
    """連結的主機名稱（小寫、去掉帳號、連接埠、www）；相對網址、tel: 等不換網站的連結為空字串。"""
    url = ENTITY.sub(lambda e: htmllib.unescape(e.group()), href)
    m = ABSOLUTE.match(re.sub(r"[\t\r\n]", "", url))
    return _bare(re.sub(r":[0-9]*$", "", m.group(1).rpartition("@")[2]).removesuffix(".")) if m else ""


def _off_site(anchor: str, host: str) -> bool:
    """這段 <a …> 連到別的網站；同網域（不計 www）、上下層網域算站內，中文網域無法和 punycode 比對，也算站內。"""
    m = HREF.search(anchor[:anchor.find(">") + 1])
    target, own = _link_host(m.group(1) or m.group(2) or m.group(3) or "") if m else "", _bare(host.removesuffix("."))
    return bool(target) and target.isascii() and not (_on_domain(target, own) or _on_domain(own, target))


def _mute_comments(html: str) -> str:
    """註解裡的標籤不是連結：把註解中的 < 換成空白，文字照留。沒有結尾的註解保留原樣。"""
    out, pos = [], 0
    while (start := html.find("<!--", pos)) != -1 and (end := html.find("-->", start + 2)) != -1:
        out += [html[pos:start], html[start:end].replace("<", " ")]
        pos = end
    return "".join(out + [html[pos:]])


def drop_off_site_links(html: str, host: str) -> str:
    """去掉連到別的網站的連結（含連結文字）；最後一個沒有結尾的連結保留。"""
    html = _mute_comments(drop_blocks(html))
    marks = list(ANCHOR.finditer(html))
    out, pos = [], 0
    for m, after in zip(marks, marks[1:]):
        if not m.group(1) and _off_site(html[m.start():after.start()], host):
            out += [html[pos:m.start()], " "]
            pos = after.start()
    return "".join(out + [html[pos:]])


def _ad_claims(html: str, text: str, host: str) -> List[str]:
    """療效用語；有主機名稱時不計站外連結的文字（別人網站的標題不是這一站的宣稱）。"""
    claims = _found(AD_CLAIMS, text)
    if len(claims) < AD_MIN or not host:
        return claims
    return _found(AD_CLAIMS, _compact(drop_off_site_links(html, host)))


def page_type(html: str, shop_min: int = SHOP_MIN, host: str = "") -> Optional[PageHit]:
    """優先序：一頁式電商（電子煙改判違禁品）> 廣告不實 > 博弈 > 色情。host：轉址後的最終主機名稱。"""
    text = _compact(html)
    shop = _shop(text)
    if len(shop) >= shop_min and SHOP_REQUIRED in shop:
        vape = _found(VAPE_TERMS, text)
        return ("illegal_goods", vape) if len(vape) >= VAPE_MIN else ("shop_scam", shop)
    claims = _ad_claims(html, text, host)
    if len(claims) >= AD_MIN:
        return "false_ad", claims
    checks = (("gambling", _gambling), ("adult", lambda t: _found(PAGE_ADULT, t)))
    for risk, match in checks:
        hits = match(text)
        if hits:
            return risk, hits
    return None


def page_evidence(html: str) -> PageEvidence:
    """只看首頁；無效頁面不比對頁面規則（停放頁常帶博弈廣告）。"""
    return site_evidence(html, [])


def site_evidence(home: str, subpages: Sequence[Tuple[str, Optional[str]]], host: str = "",
                  final_urls: Mapping[str, str] = MappingProxyType({})) -> PageEvidence:
    """首頁＋同網域子頁面 (網址, HTML)：頁面規則首頁優先、再依序看子頁面；可疑訊號取聯集。
    有 host 時首頁先比對品牌釣魚（需要網域判斷是否為官方網站）。
    final_urls：各頁（首頁為 ""）轉址後的網址，不實廣告規則用來判斷連結是否站外；沒有就用 host。"""
    if is_placeholder(home):
        return NO_PAGE
    pages = [("", home)] + [(u, h) for u, h in subpages if h and not is_placeholder(h)]
    phish = phishing_hit(home, host) if host else None
    hits = ((u, phish if not u and phish else page_type(h, SUBPAGE_SHOP_MIN if u else SHOP_MIN, _final_host(final_urls.get(u, ""), host)))
            for u, h in pages)
    hit_url, hit = next(((u, t) for u, t in hits if t), ("", None))
    signals = sorted({sig for _, h in pages for sig in page_signals(h)})
    words = tuple(dict.fromkeys(f"{w}@{_word_path(u)}" for u, h in pages for w in signal_words(h)))
    return PageEvidence(hit, True, signals, hit_url, signal_words=words)


def _final_host(url: str, host: str) -> str:
    return urlsplit(url).hostname or host


def _word_path(url: str) -> str:
    """證據裡的頁面路徑：首頁為 /；去掉會打斷證據格式的 ; | 與空白，最多 WORD_PATH_MAX 字。"""
    path = urlsplit(url).path if url else "/"
    return re.sub(r"[;|\s]", "", path or "/")[:WORD_PATH_MAX]


def _bare(host: str) -> str:
    host = host.lower()
    return host[4:] if host.startswith("www.") else host


def _page_url(href: str, host: str) -> Optional[str]:
    """同網域、非首頁、非資源檔的網址（去掉 #）；其他（含 http://[bad 這類無法解析的）回傳 None。"""
    try:
        url = urldefrag(urljoin(f"http://{host}/", href.strip()))[0]
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or _bare(parts.hostname or "") != _bare(host):
        return None
    if parts.path in ("", "/") and not parts.query or parts.path.lower().endswith(ASSET_EXT):
        return None
    return url


def same_site_links(html: str, host: str, limit: int) -> List[str]:
    """首頁上同網域頁面連結，依出現順序去重，最多 limit 個。"""
    hrefs = re.findall(r'href=["\']([^"\']+)', drop_blocks(html), re.I)
    urls = [u for u in (_page_url(h, host) for h in hrefs) if u]
    return list(dict.fromkeys(urls))[:limit]


def page_signals(html: str) -> List[str]:
    """可疑訊號類別：博弈、色情詞任一個（不需達門檻）或 SIGNAL_TERMS；單一電商特徵或療效用語太常見，不算；APK 下載連結記為 apk。"""
    text = _compact(html)
    found = {"gambling"} if _found(PAGE_GAMBLING, text) else set()
    found |= {"adult"} if _found(PAGE_ADULT, text) else set()
    found |= {"apk"} if has_apk_link(html) else set()
    found |= {"cloaked"} if is_cloaked(html) else set()
    return sorted(found | {k for k, words in SIGNAL_TERMS.items() if _found(words, text)})


def signal_words(html: str) -> List[str]:
    """page_signals 博弈、色情與 SIGNAL_TERMS 各類命中的詞，依詞表順序。"""
    text = _compact(html)
    lists = (PAGE_GAMBLING, *SIGNAL_TERMS.values(), PAGE_ADULT)
    return list(dict.fromkeys(w for words in lists for w in words if w in text))


def has_apk_link(html: str) -> bool:
    """連結或 script 中有 .apk 檔案網址（只看副檔名，不下載）。"""
    return any(APK.search(t) for t in APK_SPLIT.split(html))


# 加密頁面：真正內容編碼後藏在一個佔頁面大半的 script，瀏覽器執行時才解開寫進網頁，
# 讓不執行 JavaScript 的檢查只看到填充字（12/08 曝光點取樣漏抓的 APK 下載頁）。
# 屬性長度設上限：大量沒有 > 的 <script 開頭不會讓每次比對都掃到頁尾（二次方變慢）
SCRIPT = re.compile(r"<script\b([^>]{0,500})>(.*?)(?:</script\s*>|\Z)", re.S | re.I)  # 頁面被截斷時 script 沒有結尾
# 有 type 但不是 JavaScript 的 script 是資料區塊（Spotify 的 text/plain、JSON），瀏覽器不執行
SCRIPT_TYPE = re.compile(r"""(?:^|\s)type\s*=\s*["']?([^"'\s>]*)""", re.I)
JS_TYPES = ("", "module", "text/javascript", "application/javascript", "text/ecmascript", "application/ecmascript",
            "application/x-javascript", "text/x-javascript", "text/jscript")
B64_RUN = re.compile(r"[A-Za-z0-9+/=]+")
CLOAK_PAYLOAD = 100_000  # 編碼字串至少這麼長（字元）
# 解碼呼叫，或偵測自動化瀏覽器（webdriver、PhantomJS、Nightmare）：頁面過大被截斷時解碼程式常在尾端沒抓到
CLOAK_CUES = ("atob(", "fromCharCode", "eval(", "webdriver", "callPhantom", "__nightmare")


def is_cloaked(html: str) -> bool:
    """有一個 script 佔頁面一半以上、含超長編碼字串（data URI 圖片不算）和解碼或反自動化程式。"""
    scripts = (js for attrs, js in SCRIPT.findall(html) if _runs(attrs))
    return any(len(js) * 2 >= len(html) and _has_cue(js) and _has_payload(js) for js in scripts)


def _runs(attrs: str) -> bool:
    m = SCRIPT_TYPE.search(attrs)
    return (m.group(1).split(";")[0].strip().lower() if m else "") in JS_TYPES  # 去掉 ;charset= 等參數


def _has_cue(js: str) -> bool:
    return any(c in js for c in CLOAK_CUES)


def _has_payload(js: str) -> bool:
    return any(len(m.group()) >= CLOAK_PAYLOAD and not js.endswith("base64,", 0, m.start())
               for m in B64_RUN.finditer(js))


# 品牌釣魚：<title> 出現常被冒用的品牌（shared/brands.json：台灣品牌與公民社會常遇到的國際服務），網域不是該品牌的官方網域，且有密碼、卡號或身分證欄位
_BRAND_FILE = Path(__file__).resolve().parents[2] / "shared" / "brands.json"


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text.lower())


_BRAND_DATA = json.loads(_BRAND_FILE.read_text(encoding="utf-8"))
BRANDS = [(k, [_squash(n) for n in b["names"]], b["domains"]) for k, b in _BRAND_DATA["brands"].items()]
# 官方網域底下任何人都能發布頁面的主機（sites.google.com 等），一律不算官方
USER_CONTENT_HOSTS = tuple(_BRAND_DATA["user_content_hosts"])
PASSWORD_FIELD = re.compile(r"type\s*=\s*[\"']?password", re.I)
# 比對時頁面文字已去空白，英文片語也寫成不含空白
CREDENTIAL_WORDS = (("card", ("信用卡", "卡號", "cvv", "安全碼", "cardnumber", "securitycode")),
                    ("id", ("身分證字號", "身份證字號")), ("otp", ("簡訊驗證碼", "verificationcode")))
# 屬性長度設上限：大量沒有 > 的 <title 開頭不會讓每次比對都掃到頁尾（二次方變慢）
TITLE = re.compile(r"<title[^>]{0,500}>([^<]*)</title", re.I)


def _on_domain(host: str, d: str) -> bool:
    return host == d or host.endswith("." + d)


def _official(host: str, domains: Sequence[str]) -> bool:
    if any(_on_domain(host, d) for d in USER_CONTENT_HOSTS):
        return False
    return host.endswith(".gov.tw") or any(_on_domain(host, d) for d in domains)


def _credential_kinds(html: str) -> List[str]:
    if not re.search(r"<input\b", html, re.I):
        return []
    text = _compact(html)
    words = [kind for kind, ws in CREDENTIAL_WORDS if _found(ws, text)]
    return (["password"] if PASSWORD_FIELD.search(html) else []) + words


def phishing_hit(html: str, host: str) -> Optional[PageHit]:
    """("phishing", ["brand:<key>", 欄位種類...]) 或 None。"""
    m = TITLE.search(html)
    title = _squash(htmllib.unescape(m.group(1))) if m else ""
    brand = next(((k, ds) for k, names, ds in BRANDS if title and any(n in title for n in names)), None)
    if not brand or _official(host.lower(), brand[1]):
        return None
    kinds = _credential_kinds(html)
    return ("phishing", [f"brand:{brand[0]}"] + kinds) if kinds else None
