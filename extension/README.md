# Jam 瀏覽器擴充功能原型（Phase 0，不上架）

開啟網頁前檢查網域是否在 Jam 的名單上，有就先顯示警告頁。只做這件事；帳號、Jam+、命中計數（白皮書 §15.5）、Merkle 證明驗證都不在原型範圍。

## 運作方式與隱私（白皮書 §9.2、§15.1）

1. 每天下載一次 Bloom Filter（`GET /functions/v1/bloom`，約 1.2 MB，所有人下載同一個檔案，帶 ETag，沒變就回 304）。
2. 每次主頁面導覽開始時，在本機算出網域及其上層網域的 `sha256(domain:<host>)`，先查 Bloom Filter。
   **沒命中就結束，完全不連網**（絕大多數網頁）。
3. 可能命中（真的在名單上，或約 1% 誤判）才呼叫 `lookup`，只送雜湊前 8 個十六進位字元；
   回傳同前綴的所有紀錄後，在本機比對完整雜湊。結果在記憶體快取 5 分鐘。
4. 只有 `ACTIVE` 且標為 `DANGEROUS`／`CRITICAL` 的正式名單項目會警告；待審、已下架、自動判斷結果不會。
5. 「仍要前往」只記住主機名稱，存在 `storage.session`，關閉瀏覽器就清空。
6. 「分析這個網站」（彈出視窗）會送出完整網址，所以只在使用者按下按鈕時執行，按鈕旁有說明。
7. 不送 cookie、不帶任何識別碼、不記錄瀏覽歷史、不載入外部字型。權限只有 `webNavigation`、`storage`、`activeTab`
   與 API 網域。

已知限制：Chrome MV3 不能暫停請求，需要連網查詢時（Bloom 命中）頁面可能已開始載入一瞬間才被導走；
Bloom 檔還沒下載成功前不做檢查（fail open），彈出視窗會顯示「Can't check right now」。

## 建置與安裝

```bash
npm run shared      # 同步 shared/ 到 extension/src/shared/
npm run extension   # 產生 extension/dist/chrome 與 extension/dist/firefox
```

- **Chrome／Edge**：`chrome://extensions`（Edge 為 `edge://extensions`）→ 開啟開發人員模式 →「載入未封裝項目」→ 選 `extension/dist/chrome`。
- **Firefox 128+**：`about:debugging#/runtime/this-firefox` →「載入暫用附加元件」→ 選 `extension/dist/firefox/manifest.json`（關閉 Firefox 後會移除）。

本機 API：`node extension/build.mjs --api http://127.0.0.1:55321/functions/v1`，並先 `npm run bloom`（`DATABASE_URL` 指向本機）。

## 測試

- 單元測試（在 `npm test` 內）：`test/bloom.test.mjs`、`test/extension.test.mjs`，包含「Bloom 沒命中不連網」「只送 8 字元前綴」與 manifest 權限檢查。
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
- Firefox：手動載入後開一個名單網域確認警告頁；`web-ext lint` 尚未在本機執行過。
