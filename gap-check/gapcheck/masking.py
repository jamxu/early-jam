"""送給模型前的遮蔽：Email、電話、通訊帳號、身分證字號、台灣地址門牌與網址參數。人名無法可靠辨識，不處理。

重複次數都有上限，或只從少數位置開始比對，整頁文字也能在線性時間內處理完。
"""
import re

MASK = "•••"
FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")
# 前面可以直接接中文字，但不能是英文字（online、big）
ACCOUNT = r"(?<![A-Za-z])(?:line|telegram|whatsapp|wechat|skype|instagram|ig|qq|微信|賴)"
ID_WORD = r"(?:[\s_]?id|[\s]?[帳账]?[號号])"
MASKS = (
    (re.compile(r"(https?://[^\s?#;；|]{1,2000})[?#][^\s;；|]*"), r"\1?…"),
    (re.compile(r"[A-Za-z0-9._%+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}"), MASK),
    (re.compile(r"((?:line\.me|lin\.ee|t\.me|wa\.me)/)[^\s;；|]+", re.I), r"\1" + MASK),
    (re.compile(rf"({ACCOUNT}{ID_WORD}?\s?[:：=]\s?|{ACCOUNT}{ID_WORD}\s)@?[\w.+-]+", re.I), r"\1" + MASK),
    (re.compile(rf"({ACCOUNT}\s|微信|賴)@?(?=[A-Za-z_.-]{{0,40}}\d)[\w.-]+", re.I), r"\1" + MASK),
    (re.compile(r"@[A-Za-z0-9][\w.-]{3,}"), MASK),
    (re.compile(r"(?<![A-Za-z0-9])[A-Za-z][1289]\d{8}(?!\d)"), MASK),
    (re.compile(r"(?<![A-Za-z0-9_/.+-])(?:\+\d|0\d|\(0\d|886|1[3-9]\d)[\d\s().-]{6,20}\d"), MASK),
    (re.compile(r"((?:tel|phone|mobile|fax|電話|手機|專線|傳真)[\s.:：-]{0,3})\(?\d[\d\s().-]{6,20}\d", re.I), r"\1" + MASK),
    (re.compile(r"((?:路|街|大道|段|巷|弄)\s?)\d{1,5}(?:\s?[-之]\s?\d{1,4})?\s?號(?:\s?之\s?\d{1,4})?(?:\s?\d{1,3}\s?(?:樓|F))?"),
     r"\1" + MASK),
)


def inert(text: str) -> str:
    """網站提供的文字不能組出 </evidence>、<page> 之類的標記，跳出資料區。"""
    return text.replace("<", "＜").replace(">", "＞")


def mask_text(text: str) -> str:
    text = text.translate(FULLWIDTH_DIGITS)
    for pattern, replacement in MASKS:
        text = pattern.sub(replacement, text)
    return text
