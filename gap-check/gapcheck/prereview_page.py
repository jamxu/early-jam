"""LLM 預審用的首頁節錄：標題、開頭文字，以及規則命中的字詞在頁面上的前後文。先遮蔽再截斷，帳號不會被切半而漏掉。"""
import re
from typing import List, Mapping, NamedTuple, Optional

from gapcheck.masking import inert, mask_text
from gapcheck.pagecheck import MIN_CONTENT_CHARS, SHOP_SIGNALS, TITLE, html_text

EXCERPT_CHARS = 1500
TITLE_CHARS = 200
CONTEXT_CHARS = 100
MAX_QUOTES = 5
EVIDENCE_WORDS = re.compile(r"(?:^|[;；]\s*)(page|words)=([^;；]*)")


class Page(NamedTuple):
    url: str
    captured_at: str
    title: str
    text: str


def page_of(stored: Mapping[str, str]) -> Optional[Page]:
    """tools/page-html.mjs 的一筆擷取；幾乎沒有可見文字（多半靠 JavaScript 顯示）時當成沒有頁面。"""
    text = html_text(stored["html"])
    if len(re.sub(r"\s+", "", text)) < MIN_CONTENT_CHARS:
        return None
    title = TITLE.search(stored["html"])
    return Page(stored["url"], stored["captured_at"], html_text(title.group(1)) if title else "", text)


def evidence_terms(note: str) -> List[str]:
    """證據裡命中的字詞；假購物的類別代號（cod、line…）換成實際比對的字詞。"""
    names = [w.split("@")[0].strip() for _, value in EVIDENCE_WORDS.findall(note) for w in value.split("|")]
    terms = [t for n in names if n for t in SHOP_SIGNALS.get(n, (n,))]
    return list(dict.fromkeys(terms))


def _quote(term: str, text: str) -> Optional[str]:
    """開頭節錄之後第一次出現的字詞與前後文；開頭已經有就不重複。"""
    m = re.search(re.escape(term), text, re.I)
    if not m or m.end() <= EXCERPT_CHARS:
        return None
    return text[max(0, m.start() - CONTEXT_CHARS):m.end() + CONTEXT_CHARS]


def page_block(page: Page, note: str) -> str:
    text = mask_text(page.text)
    quotes = [q for q in (_quote(t, text) for t in evidence_terms(note)) if q][:MAX_QUOTES]
    lines = [f"網址：{mask_text(page.url)}", f"擷取日：{page.captured_at}", f"標題：{mask_text(page.title)[:TITLE_CHARS]}",
             f"開頭文字：{text[:EXCERPT_CHARS]}", *(f"命中處：…{q}…" for q in quotes)]
    return "<page>\n" + "\n".join(map(inert, lines)) + "\n</page>"
