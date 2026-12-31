# Jam 瀏覽器擴充功能原型（Phase 0，不上架）

開啟網頁前檢查網域是否在 Jam 的名單上，有就先顯示警告頁。只做這件事；帳號、Jam+、命中計數（白皮書 §15.5）、Merkle 證明驗證都不在原型範圍。

## 運作方式與隱私（白皮書 §9.2、§15.1）

1. 每天下載一次 Bloom Filter（`GET /functions/v1/bloom`，約 1.2 MB，所有人下載同一個檔案，帶 ETag，沒變就回 304）。
   檔案帶 Jam 發布金鑰的 Ed25519 簽章（`shared/signedfeed.js`，公鑰內建在 `src/key.js`）：簽章不對、沒簽章或 epoch 比手上的舊，
   就不採用、繼續用舊檔。下載網址是清單（`api.js` 的 `BLOOM_SOURCE`），依序嘗試；目前只有 Jam 的 API，鏡像之後加在後面。
2. 每次主頁面導覽開始時，在本機算出網域及其上層網域的 `sha256(domain:<host>)`，先查 Bloom Filter。
   **沒命中就結束，完全不連網**（絕大多數網頁）。
3. 可能命中（真的在名單上，或約 1% 誤判）才呼叫 `lookup`，只送雜湊前 8 個十六進位字元；
   回傳同前綴的所有紀錄後，在本機比對完整雜湊。結果在記憶體快取 5 分鐘。
4. 只有 `ACTIVE` 且標為 `SUSPICIOUS` 以上的正式名單項目會警告；待審、已下架、暫停中的不會。
   **分級警告**（`respond.js`）：`DANGEROUS`／`CRITICAL`（人工確認或公開名單）導到整頁警告；
   `SUSPICIOUS`（只有 Jam 自動判斷）**不整頁攔截**，工具列圖示顯示橘色「!」，彈出視窗說明理由。
   使用者在彈出視窗按「Turn on」授權選用的網站存取權限（`optional_host_permissions`，安裝時不會跳出）後，
   可疑網站頁面最上方會插入橫幅（封閉 Shadow DOM、只用文字節點），附「See why」「Report a mistake」（都連到結果頁，
   網域放在 `#` 後面，不會送到伺服器）和「Got it」；按 Got it 後同一分頁、同一網站不再顯示，關閉分頁就清除（`storage.session`）。
   橫幅不讀取頁面內容、不送出任何資料。
5. 「仍要前往」只記住主機名稱，存在 `storage.session`，關閉瀏覽器就清空。
6. 「Send this site to Jam」（彈出視窗，只在網站不在名單上時出現）只送網域（例如 `shop.example.com`），路徑、查詢字串和 # 後面都不送；
   只在使用者按下按鈕時執行，按鈕旁有說明。Jam 收到後自動分析、存成待審（`analyze`），同一網站別人再送出算佐證。
   社群與通訊平台的帳號頁（`facebook.com/<帳號>`、`line.me/ti/p/…` 等）不送出：只送網域會變成回報整個平台；回報帳號另外處理。
7. 不送 cookie、不帶任何識別碼、不記錄瀏覽歷史、不載入外部字型。權限只有 `webNavigation`、`storage`、`activeTab`、`scripting`、`contextMenus`
   與 API 網域；網站存取權限是選用的，只在使用者開啟橫幅時要求。

已知限制：Chrome MV3 不能暫停請求，需要連網查詢時（Bloom 命中）頁面可能已開始載入一瞬間才被導走；
Bloom 檔還沒下載成功前不做檢查（fail open），彈出視窗會顯示「Can't check right now」。

## 建置與安裝

```bash
npm run shared      # 同步 shared/ 到 extension/src/shared/
npm run extension   # 產生 extension/dist/chrome 與 extension/dist/firefox
```

- **Chrome／Edge 137+**：`chrome://extensions`（Edge 為 `edge://extensions`）→ 開啟開發人員模式 →「載入未封裝項目」→ 選 `extension/dist/chrome`。
- **Firefox 140+**：`about:debugging#/runtime/this-firefox` →「載入暫用附加元件」→ 選 `extension/dist/firefox/manifest.json`（關閉 Firefox 後會移除）。

本機 API：`npm run bloom` 需要簽章金鑰，本機用自己產生的測試金鑰（不要用正式私鑰）：

```bash
mkdir -m 700 ~/jam-dev && node tools/signing.mjs new ~/jam-dev
JAM_SIGNING_KEY=$(cat ~/jam-dev/jam-signing.key) npm run bloom          # DATABASE_URL 指向本機
node extension/build.mjs --api http://127.0.0.1:55321/functions/v1 --key ~/jam-dev/jam-signing.pub.pem
JAM_PUBLIC_KEY=~/jam-dev/jam-signing.pub.pem npm run e2e -- <列入的網域>   # e2e 也要指定同一把公鑰
```

## 測試

- 單元測試（在 `npm test` 內）：`test/bloom.test.mjs`、`test/extension.test.mjs`、`test/extension-banner.test.mjs`（「可疑不會整頁攔截」「沒授權不插入橫幅」），包含「Bloom 沒命中不連網」「只送 8 字元前綴」與 manifest 權限檢查。
- 端對端（需要 Playwright，不在 CI）：
  ```bash
  # 本機 Supabase functions（預設 http://127.0.0.1:55321/functions/v1）
  PLAYWRIGHT_MODULE=<playwright 套件路徑>/index.mjs npm run e2e -- signnol.com [截圖資料夾]
  # 正式環境（正式 bloom 端點回 200 時才能跑）
  JAM_API=https://gotpajbondtyhqpparjb.supabase.co/functions/v1 PLAYWRIGHT_MODULE=… npm run e2e -- signnol.com
  ```
  Playwright 不是專案依賴；本機若用過 `npx playwright`，套件通常在 `~/.npm/_npx/*/node_modules/playwright/index.mjs`。
  執行時 `dist/` 會暫時指向記錄用代理，結束後（不論成敗）自動重建回正式 API。
  所有網域都導向本機假網頁，API 經過記錄用代理；檢查正常網站不被攔、名單網域與其子網域導向警告頁、
  「仍要前往」可通過，且所有 API 請求都不含網域名稱。
- 可疑網站與互動前提醒（需要 Playwright，不需要 Supabase）：
  ```bash
  PLAYWRIGHT_MODULE=<playwright 套件路徑>/index.mjs npm run e2e:guard -- [截圖資料夾]
  ```
  用臨時金鑰簽一份只含一個網站的 bloom，本機假 API 一律回「可疑」，並在建置出的 manifest 加上網站存取權（等於使用者已授權）。
  檢查橫幅出現、頁面不被攔截，點密碼欄位、送出表單（表單確實沒送出）、點 LINE 連結、複製錢包地址都會先提醒，
  且 API 請求不含網域或地址。開源版沒有錢包判斷，會略過錢包那一步。結束後同樣自動重建回正式版。
- Firefox：手動載入後開一個名單網域確認警告頁；`web-ext lint` 尚未在本機執行過。
