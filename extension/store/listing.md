# Chrome Web Store listing: Scam Jammer

Text to paste into the Chrome Web Store developer dashboard. The name comes from the manifest (`extension/build.mjs`).
Keep every claim here in step with `jam-site/privacy.html` and the code.

## Store fields

| Field | Value |
|---|---|
| Name | Scam Jammer (zh-TW listing title: 詐騙干擾器) |
| Category | Tools |
| Language | English (default); add a zh-TW listing with the text below (the name 詐騙干擾器 comes from `_locales/zh_TW`) |
| Privacy policy URL | https://jambrowser.com/privacy |
| Homepage URL | https://jambrowser.com/ |
| Support URL | https://github.com/jamxu/early-jam/issues |

## Short description (at most 132 characters)

en: Install it now for your parents and children to help keep them from scams. Warns before known scam sites open.

zh-TW: 請立即幫你的長輩與子女安裝，避免詐騙。開啟已知詐騙網站前先警告，檢查在你的電腦上進行，不送瀏覽紀錄。

## Detailed description (en)

**Install it now for your parents and children, to help keep them from scams.** Scams reach older parents through
LINE links and children through games and shopping sites; a warning before the page opens gives them a moment to stop. When you set it up for them, turn on site access in the
menu so suspicious sites get the banner and prompts too.

Scam Jammer warns you before a known scam site opens: fake shops, fake investment and gambling sites, phishing pages
and look-alike login pages. It is built in Taiwan and uses Taiwan's 165 anti-fraud data among its sources.

- Listed scam sites: a full-page warning appears before the page loads. You can still choose "Open it anyway".
- Suspicious sites (turn on site access in the menu): a banner appears, and the extension asks before you enter a
  password or card number, submit a form, add a LINE contact or copy a wallet address.
- Report a site: press "Send this site to JamBrowser" in the menu. Only the site's host name is sent.

Privacy: sites are checked on your device against a downloaded list. Your browsing history is never collected. On a
possible match only one or a few 8-character hash prefixes are sent, never the address. No accounts, cookies or tracking.
The code is open source (Apache-2.0): https://github.com/jamxu/early-jam

Wrongly flagged? “Report a mistake” in the warning opens the site's result page, which explains how site owners appeal
by email to appeal@jambrowser.com. Other questions: https://github.com/jamxu/early-jam/issues

## Detailed description (zh-TW)

The extension shows Chinese in a zh-TW browser (`extension/src/_locales/zh_TW`), so this text quotes its Chinese labels.

**請立即幫你的長輩與子女安裝，避免詐騙。** 長輩常在 LINE 收到詐騙連結，孩子常在遊戲與購物網站遇到詐騙；
頁面打開前先跳出警告，讓他們有機會停下來。幫家人安裝時，記得在選單開啟網站存取權限，可疑網站才會顯示提醒。

詐騙干擾器會在已知詐騙網站開啟前先警告你，包括假購物、假投資、博弈、釣魚和仿冒登入頁。
在台灣開發，名單來源包含 165 反詐騙資料。

- 已列入名單的詐騙網站：頁面載入前先顯示整頁警告，你仍可按「仍要開啟」前往。
- 可疑網站（在選單中開啟網站存取權限後）：頁面上方顯示提醒橫幅；輸入密碼或卡號、送出表單、加 LINE 好友、
  複製錢包地址前會先問你一次。
- 回報網站：在選單按「送出這個網站給 JamBrowser」，只會送出網域名稱。

隱私：檢查在你的電腦上用下載的名單進行，不收集瀏覽紀錄；可能命中時只送出一到數個 8 碼雜湊前綴，不送網址。
沒有帳號、Cookie 或追蹤。原始碼公開（Apache-2.0）：https://github.com/jamxu/early-jam

被誤判了？按警告裡的「回報誤判」會開啟該網站的結果頁，網站經營者可依頁面說明寄信到 appeal@jambrowser.com 申訴。
其他問題請到 https://github.com/jamxu/early-jam/issues。

## Privacy practices tab

**Single purpose**: Warn users before they open known or suspected scam websites.

**Permission justifications**

| Permission | Justification |
|---|---|
| `webNavigation` | Check each site as it opens and redirect listed scam sites to the extension's warning page. |
| `storage` | Remember, for the current browser session, sites the user chose to open anyway and banners they hid. |
| `activeTab` | When the user opens the popup, read the current tab's address to show its status (checked on the device); on "Send this site to JamBrowser", send only its host name. |
| `scripting` | Add the warning banner and the before-you-act prompts to sites flagged as suspicious. |
| `contextMenus` | Add "Check this link with Scam Jammer" to the right-click menu on links; the link is checked on the device like a pasted one. |
| Host: JamBrowser API, `feed.jambrowser.com` | Download the signed list of scam sites and send hash prefixes on a possible match. |
| Optional host: all sites | Off until the user turns it on; needed to show the banner and prompts on suspicious sites. |

**Remote code**: No. All code ships in the package.

**Data usage** (declare conservatively; transmitted data counts even when hashed):
- Web history: yes. On a possible match, 8-character SHA-256 prefixes of the visited site and its parent domains are
  sent; they are shared by many unrelated sites, carry no user identifier and are not stored with any. The server adds
  one to a daily count for each listed site a prefix returns (only the listed site, date and count; no IP or prefix).
- Website content: yes. The host name of a site the user chooses to report, sent only on that button press.
- All other categories (personally identifiable information, health, financial, authentication, personal
  communications, location, user activity): no.
- Certify: not sold, not used for unrelated purposes, not used for creditworthiness.

## Store icon (128×128)

Upload `extension/src/icons/icon-128.png`, rendered with the other extension icons from `jam-site/favicon.svg` by
`node extension/store/icons.mjs`.

## Screenshots (1280×800)

`node extension/store/shots.mjs` writes the same four shots in English and Chinese to `extension/store/shots/en/` and
`extension/store/shots/zh_TW/` (not committed). Upload `en/` to the default listing and `zh_TW/` to the zh-TW listing.
It does not load the extension (Chromium on macOS shows extensions only in the system language): it serves the
extension's own pages and injected banner and guard with the chosen `_locales` file, on fictional `.example` sites.

1. `1-warning.png`: full-page warning on a listed scam shop.
2. `2-banner-card.png`: banner on a suspicious shop and the question before typing a card number.
3. `3-guard-line.png`: banner on a suspicious investment page and the question before adding a LINE contact.
4. `4-popup-send.png`: the menu after "Send this site to JamBrowser", with the automatic check's reasons. A mock-up: the menu
   is drawn over the page, and the check's answer is a fixed example, not a real analysis.
