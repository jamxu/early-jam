# gap-check：165 詐騙網域防護缺口驗證

檢查政府「遭停止解析涉詐網站」清單中的網域，在三個層面的實際狀態：

1. **台灣 ISP DNS**：是否已被停止解析（回傳 NXDOMAIN 或警示頁 IP）。
2. **公共 DNS（Cloudflare DoH）**：網域是否仍存活；改用 8.8.8.8 或 DoH 的使用者能否繞過封鎖。
3. **Google Safe Browsing**：是否已被標記（需 API 金鑰）。

「缺口」定義為：ISP DNS 仍可解析，且 Safe Browsing 未標記。這是 Jam 這類第三方防護唯一能額外提供價值的部分。

## 執行環境

- 必須在**台灣 ISP 網路**上執行，系統 DNS 使用 ISP 預設（不可開 VPN、不可手動設定 8.8.8.8）。
- 只用 Python 3.9+ 標準函式庫。
- Safe Browsing Lookup API 限非商業用途；商業用途須改用 Web Risk API。

## 用法

```bash
cd gap-check
python3 run.py                                   # 最近 3 個月抽 1,000 筆，不查 Safe Browsing
SAFE_BROWSING_API_KEY=xxx python3 run.py          # 加查 Safe Browsing
python3 run.py --months 1 --sample 0 --csv out/result.csv   # 最近 1 個月全部並輸出逐筆結果
python3 -m unittest discover tests               # 單元測試
```

## 資料來源

- [165反詐騙諮詢專線_遭停止解析涉詐網站](https://data.gov.tw/dataset/176455)（內政部警政署，政府資料開放授權條款第 1 版，每月更新）

## 限制

- 只能檢查網域**被列入清單之後**的狀態。從詐騙網站上線到被停止解析之間的空窗期，無法從這份清單回推。
- 清單只有月份精度，無法計算精確的處理時間。
- 系統 DNS 若經過路由器轉送，結果反映的是路由器上游的 DNS。

## 每日搶先偵測（daily_watch.py）

每天下載 WhoisDS 前一天的新註冊網域，名稱評分 ≥ 4.20（誤擋率約 0.1%）者查 Safe Browsing、台灣 ISP DNS、165 清單，
貼上風險標籤附加到 `out/watch/labels.csv`。需要 `SAFE_BROWSING_API_KEY`，缺少時不寫入（避免誤判「當時未公開」）。

| risk_type | 判定 |
|---|---|
| phishing / malware | Safe Browsing：SOCIAL_ENGINEERING → phishing；MALWARE、UNWANTED_SOFTWARE、POTENTIALLY_HARMFUL_APPLICATION → malware |
| gambling / adult | 名稱關鍵字（長字子字串比對、短字整詞比對，避免 betterhealth 之類誤判），且首頁有可疑訊號 |
| fraud | 名稱評分命中 brand、com_tw_imitation、tw_token、gov，且首頁有可疑訊號；`impersonates` 填品牌對應的 165 網站性質 |
| phishing（頁面） | 首頁 `<title>` 出現台灣常被冒用的品牌（`shared/brands.json`：蝦皮、7-11、中華郵政、財政部、銀行等），網域不是該品牌的官方網域（`.gov.tw` 一律視為官方），且頁面有密碼欄位，或有輸入框加上信用卡、身分證字號、簡訊驗證碼等字詞；evidence 記 `page=brand:<品牌>|password` 等 |
| shop_scam / false_ad / gambling / adult / gore | 首頁與同網域子頁面 HTML 文字（只對 DNS 可連者抓首頁；首頁有實際內容時再抓首頁上最多 10 個同網域連結頁面，子頁面的一頁式電商需命中 3 類特徵，命中子頁面時 evidence 記 `page_url=`；預設 UA 沒有頁面規則命中時，再用 LINE 內建瀏覽器（iPhone）的 UA 抓一次，手機版證據較強才採用並記 `ua=mobile`；首頁或子頁面連到 `.apk` 檔記為可疑訊號 `apk`（只滿足名稱規則需要的訊號，不單獨標記；2026-11-27 量測：已標記可連線 213 個網域 0 個有 APK 連結，熱門網站 121 個中 2 個有）；不執行 JavaScript、每頁上限 1MB、逾時 10 秒）：一頁式電商需命中 2 類特徵（貨到付款、限時、立即購買、LINE）；廣告不實需 2 個療效誇大用語；博弈、色情用多語專有詞（如 สล็อต、百家樂、無碼）；血腥只是文字弱訊號（confidence=low） |
| （候選，不標記） | 其他超過門檻者寫入 `out/watch/candidates.csv`（domain, score, first_seen），之後 14 天每日重抓，出現上列證據才標記，evidence 記 `cand=列入日`。2026-11-27 起不再產生 suspicious_new |

「首頁有實際內容」：可見文字至少 20 字，且不是停放頁、註冊商到期頁、中國備案攔截頁；這些無效頁面也不比對頁面規則（停放頁常帶博弈廣告）。

「可疑訊號」（`pagecheck.page_signals`）：首頁有實際內容，且命中博弈、色情詞任一個（不需達門檻），或仿冒（復刻、高仿）、投資（自選股、帶單）、博弈導流（彩票、免充值）、色情導流等弱訊號詞；evidence 記 `signals=`。

`public_at_detection`：Safe Browsing 已標記、ISP 已擋、或已在 stopped.csv 任一成立即為 true。

每次執行最後會重查標記時尚未公開、且標記於 60 天內的網域：第一次看到 ISP 擋下或 Safe Browsing 標記時，
寫一筆到 `out/watch/public_events.csv`（domain, source, public_at, evidence），作為精確到天的提前天數依據。

### 每日執行

必須在台灣 ISP 網路、不開 VPN 的機器上執行，才量得到 ISP 封鎖。

```bash
cd gap-check
mkdir -p out/watch
SAFE_BROWSING_API_KEY=<API 金鑰> python3 daily_watch.py >> out/watch/daily.log
```

用 cron 或 launchd 每天執行一次即可。漏掉的日期可手動補跑 `python3 daily_watch.py --date YYYY-MM-DD`。

## 每月評估（monthly_eval.py）

165 名單每月更新後手動執行：

```bash
curl -L -o out/stopped.csv "$(python3 -c 'from gapcheck.sources import STOPPED_CSV_URL as u; print(u)')"
python3 monthly_eval.py            # 評估最新列入月份
```

輸出 `out/watch/monthly-<民國年月>.txt`（召回率、提前天數、比 ISP／Safe Browsing 早幾天、各風險類別數量）與
`out/watch/review-<民國年月>.csv`（從「被標記但未列入」抽 50 筆，填 review_risk_type、review_note）。
召回率的分母只計入出現在每日 NRD 清單中的新列入網域；標記時已公開者不算抓到。
