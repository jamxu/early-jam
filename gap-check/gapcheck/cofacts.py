"""曝光點取樣：從 Cofacts 真的假的存檔挑出民眾轉傳來問的非熱門網址（docs/roadmap.md 批次 B「曝光點取樣基準」）。

資料授權 CC BY-SA 4.0（Cofacts 資料使用者條款）：只取網址與時間，不取訊息內文與 userId；網址去掉查詢字串
（可能夾帶電話或 token）。取樣結果只存在私有資料表，不進 CC BY 開放清單，/progress 只公開統計數字（2026-12-08 決定）。
存檔每週更新一次，所以「當下」實際是使用者送出後 0～7 天，延遲天數另外記錄。
"""
import csv
import re
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Sequence, Set, Tuple
from urllib.parse import urlsplit, urlunsplit

SCAM_CATEGORY = "nD2n7nEBrIRcahlYwQoW"  # categories.csv 的「詐騙」
POPULAR_MIN = 20  # 全部存檔中出現在 20 則以上訊息的網站算熱門（新聞、YouTube、LINE 等，2026-12-06 快照共 292 個）
PER_DAY = 20  # 每天最多取樣幾筆（2026-12-08 決定）
LOCAL_TLDS = {"local", "localhost", "internal", "lan", "home", "localdomain", "intranet", "corp"}
Link = Tuple[str, str, str]  # (articleId, url, normalizedUrl)


def host_of(url: str) -> str:
    try:
        host = (urlsplit(url.strip()).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def is_web_domain(url: str) -> bool:
    """只取 http(s) 且主機是公開網域名稱的連結；IP 位址（含 127.1、0x7f.1 這類簡寫）與內網名稱不取樣，
    避免取樣主機去連內部網路。頂層網域必須是英文字母（或 xn-- 國際化網域）。"""
    host = host_of(url)
    if not url.strip().lower().startswith(("http://", "https://")) or "." not in host:
        return False
    try:
        urlsplit(url.strip()).port  # 連接埠不合法會丟 ValueError
    except ValueError:
        return False
    tld = host.rsplit(".", 1)[1]
    return bool(re.fullmatch(r"[a-z]{2,63}|xn--[a-z0-9-]+", tld)) and tld not in LOCAL_TLDS


def clean_url(url: str) -> str:
    """去掉查詢字串、錨點與帳號密碼（可能夾帶個資或 token）；保留連接埠。"""
    parts = urlsplit(url.strip())
    netloc = (parts.hostname or "") + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def _target(link: Link) -> str:
    """短網址用 Cofacts 展開後的 normalizedUrl。"""
    return link[2] or link[1]


def popular_hosts(links: Iterable[Link], min_articles: int = POPULAR_MIN) -> Set[str]:
    pairs = {(a, host_of(_target((a, u, n)))) for a, u, n in links}
    counts = Counter(h for _, h in pairs if h)
    return {h for h, n in counts.items() if n >= min_articles}


def _candidates(created: Dict[str, str], links: Iterable[Link], since: str) -> List[Tuple[str, str, str, str]]:
    """(createdAt, host, 網址, articleId)，依送出時間排序；只留 since 之後、看得到的訊息。"""
    out = []
    for link in links:
        at, host = created.get(link[0], ""), host_of(_target(link))
        if host and at[:10] > since and is_web_domain(_target(link)):
            out.append((at, host, clean_url(_target(link)), link[0]))
    return sorted(out)


def new_samples(created: Dict[str, str], links: Iterable[Link], scam_ids: Set[str], since: str,
                seen: Set[str], popular: Set[str], per_day: int = PER_DAY) -> List[Dict[str, str]]:
    """每個網站只取最早那則；略過熱門與已取樣過的網站；每天最多 per_day 筆。"""
    rows, taken, per = [], set(seen) | set(popular), Counter()
    for at, host, url, article in _candidates(created, links, since):
        day = at[:10]
        if host in taken or per[day] >= per_day:
            continue
        taken.add(host)
        per[day] += 1
        rows.append({"host": host, "url": url, "created_at": day, "cofacts_scam": "true" if article in scam_ids else ""})
    return rows


def _rows(path: Path, cols: Sequence[str]) -> Iterator[Tuple[str, ...]]:
    """Cofacts 的 CSV 有 NUL 字元，先去掉；只讀需要的欄位。"""
    csv.field_size_limit(1 << 30)
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(line.replace("\0", "") for line in f):
            yield tuple(r[c] for c in cols)


def load_archive(folder: Path) -> Tuple[Dict[str, str], List[Link], Set[str]]:
    """(訊息 id → createdAt（只留 NORMAL）, 連結, 被社群標為詐騙的訊息 id)。不讀訊息內文。"""
    created = {i: at for i, at, s in _rows(folder / "articles.csv", ("id", "createdAt", "status")) if s == "NORMAL"}
    links = list(_rows(folder / "article_hyperlinks.csv", ("articleId", "url", "normalizedUrl")))
    cats = _rows(folder / "article_categories.csv", ("articleId", "categoryId", "status",
                                                      "negativeFeedbackCount", "positiveFeedbackCount"))
    scam = {a for a, c, s, neg, pos in cats if c == SCAM_CATEGORY and s == "NORMAL" and int(neg or 0) <= int(pos or 0)}
    return created, links, scam


def latest_day(created: Dict[str, str]) -> Optional[str]:
    return max(created.values())[:10] if created else None
