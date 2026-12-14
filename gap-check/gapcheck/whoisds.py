"""WhoisDS 每日免費新註冊網域清單（zip 內含 domain-names.txt）。"""
import base64
import io
import zipfile
from typing import List

URL = "https://www.whoisds.com//whois-database/newly-registered-domains/{token}/nrd"
MEMBER = "domain-names.txt"


def nrd_url(day: str) -> str:
    """day 為 YYYY-MM-DD；網址中的代碼是 "YYYY-MM-DD.zip" 的 base64。"""
    return URL.format(token=base64.b64encode(f"{day}.zip".encode()).decode())


def extract_domains(data: bytes) -> List[str]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        text = z.read(MEMBER).decode("utf-8", errors="replace")
    return [line.strip().lower() for line in text.splitlines() if line.strip()]
