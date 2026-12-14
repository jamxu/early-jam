"""網站是否還在線：曝光點重查（exposure_recheck）與標記在線檢查（watch_liveness）共用。

伺服器有回應就算在線（含 403、5xx）；每天都查到連不上、連續 OFFLINE_DAYS 天才算下線，
中間有沒查的日子就重新起算。連不上的這一段記成 (第一天, 最近一次查到連不上的日期)。
"""
import http.client
import ssl
import urllib.error
import urllib.request
from datetime import date

OFFLINE_DAYS = 3
USER_AGENT = "gap-check/1.0"  # 與 daily_watch.USER_AGENT 相同
TIMEOUT = 10  # 與 daily_watch.PAGE_TIMEOUT 相同


def days_between(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def is_offline(first: str, last: str) -> bool:
    """連續 OFFLINE_DAYS 天（含頭尾）都連不上。"""
    return days_between(first, last) >= OFFLINE_DAYS - 1


def streak_start(prev_first: str, prev_last: str, today: str) -> str:
    """今天連不上時這一段的第一天：昨天也連不上就接續，否則從今天重新起算。"""
    return prev_first if prev_last and days_between(prev_last, today) == 1 else today


def _context(verify: bool) -> ssl.SSLContext:
    if verify:
        return ssl.create_default_context()
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE  # 只看在不在線，憑證過期的詐騙網站仍在線
    return ctx


def reachable(url: str, verify: bool = True) -> bool:
    """伺服器有回應就算連得上，包含 403、5xx 等錯誤（擋機器人或暫時故障的網站仍在線）；連線失敗、逾時算連不上。
    verify=False 時憑證無效也算連得上（標記在線檢查用；曝光點重查維持原行為）。"""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=_context(verify)):
            return True
    except urllib.error.HTTPError:
        return True
    except (OSError, ValueError, http.client.HTTPException):
        return False


def site_alive(host: str, url: str, verify: bool = True) -> bool:
    """原始連結或首頁有回應就算連得上（系統 DNS，不受 ISP 停止解析影響）。"""
    return reachable(url, verify) or reachable(f"http://{host}/", verify)
