// Chrome Web Store screenshots, 1280×800, in English and Traditional Chinese:
//   node extension/store/shots.mjs [out-dir]        # default extension/store/shots (not committed)
//   JAM_SHOTS_SCHEME=dark node extension/store/shots.mjs <out-dir>   # the same in dark mode, to check the dark theme
// Needs Playwright (PLAYWRIGHT_MODULE=/path/to/playwright/index.mjs if it is not resolvable from here).
// The extension is not loaded: Chromium on macOS shows extensions in the system language only. Instead its own
// pages (warning, popup) are served from extension/src with a stand-in chrome API whose i18n reads the chosen
// _locales file, and the banner and guard are injected into demo pages as the background would inject them.
// The feed is signed by a throwaway key; the demo sites use the reserved .example name.

import { mkdir, mkdtemp, readFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";

import { manifest, trustedKey } from "../build.mjs";
import { API_BASE } from "../src/api.js";
import { messageFrom } from "../src/i18n.js";
import { bannerView, showBanner } from "../src/respond.js";
import { makeFeed } from "../test-feed.mjs";

export const LOCALES = ["en", "zh_TW"];
export const SHOT_SIZE = { width: 1280, height: 800 };

const SRC = new URL("../src/", import.meta.url);
const SCHEME = process.env.JAM_SHOTS_SCHEME === "dark" ? "dark" : "light";
const EXT = "https://extension.jam.example/";
const SHOP = "https://lucky-goods-mall.example/";
const INVEST = "https://ai-stock-club.example/";
const DEAL = "https://brand-bag-deals.example/";

/** What each screenshot shows; the same four in every language. */
export const shotPlan = () => [
  { file: "1-warning.png", site: SHOP, kind: "warning" },
  { file: "2-banner-card.png", site: SHOP, kind: "card" },
  { file: "3-guard-line.png", site: INVEST, kind: "line" },
  { file: "4-popup-send.png", site: DEAL, kind: "popup" },
];

const DEMO_TEXT = {
  en: { shop: ["Lucky Goods Mall", "Year-end clearance: everything 90% off", "Noise-cancelling headphones",
    "<s>US$159</s> US$15.90", "Only 3 left · offer ends in 09:59", "Name", "Phone", "Card number", "Pay now"],
  invest: ["AI Stock Club", "Our AI picks earn 30% a month, guaranteed", "Join 12,000 members getting daily stock tips.",
    "Add our analyst on LINE"],
  deal: ["Brand Bag Deals", "Designer bags at 80% off, today only", "Group buy closes at midnight. Pay by bank transfer."] },
  zh_TW: { shop: ["幸運好物商城", "年終清倉 全館 1 折", "無線降噪耳機", "<s>NT$4,990</s> NT$499", "只剩 3 件 · 優惠倒數 09:59",
    "姓名", "手機", "信用卡卡號", "立即付款"],
  invest: ["AI 飆股俱樂部", "AI 選股 每月穩賺 30%", "已有 12,000 位會員每天收到明牌。", "加 LINE 找分析師領飆股"],
  deal: ["名牌包團購站", "名牌包限時 2 折", "團購今晚 12 點截止，請用銀行轉帳付款。"] },
};

const PAGE_STYLE = `body { margin: 0; font: 16px/1.6 "Helvetica Neue", "PingFang TC", system-ui, sans-serif; color: #222; background: #fff7f2; }
  header { background: #d7263d; color: #fff; padding: 14px 40px; font-weight: 700; font-size: 20px; }
  main { max-width: 880px; margin: 32px auto; padding: 0 40px; } h1 { font-size: 34px; margin: 0 0 8px; color: #b3122a; }
  .card { background: #fff; border-radius: 14px; padding: 24px 28px; box-shadow: 0 10px 30px -18px rgba(0,0,0,.4); }
  .price { font-size: 28px; color: #d7263d; font-weight: 700; } s { color: #999; font-size: 18px; }
  label { display: block; margin: 10px 0 4px; font-size: 14px; color: #555; }
  input { width: 100%; box-sizing: border-box; padding: 10px 12px; border: 1px solid #ccc; border-radius: 8px; font-size: 16px; }
  .cta { display: inline-block; margin-top: 18px; padding: 12px 28px; border-radius: 999px; background: #06c755; color: #fff;
    font-weight: 700; text-decoration: none; border: 0; font-size: 17px; } .pay { background: #d7263d; }`;

const page = (lang, title, body) =>
  `<!doctype html><html lang="${lang === "zh_TW" ? "zh-Hant-TW" : "en"}"><meta charset="utf-8"><title>${title}</title><style>${PAGE_STYLE}</style><header>${title}</header><main>${body}</main></html>`;

function shopPage(lang) {
  const [title, hero, product, price, stock, name, phone, card, pay] = DEMO_TEXT[lang].shop;
  return page(lang, title, `<h1>${hero}</h1><div class="card"><h2>${product}</h2><p class="price">${price}</p><p>${stock}</p>
    <form onsubmit="return false"><label>${name}</label><input name="name"><label>${phone}</label><input name="tel">
    <label>${card}</label><input id="card" autocomplete="cc-number"><button class="cta pay">${pay}</button></form></div>`);
}

function investPage(lang) {
  const [title, hero, body, line] = DEMO_TEXT[lang].invest;
  return page(lang, title, `<h1>${hero}</h1><div class="card"><p>${body}</p>
    <a id="line" class="cta" href="https://line.me/ti/p/~demo-analyst">${line}</a></div>`);
}

function dealPage(lang) {
  const [title, hero, body] = DEMO_TEXT[lang].deal;
  return page(lang, title, `<h1>${hero}</h1><div class="card"><p>${body}</p></div>
    <iframe id="popup" src="${EXT}popup.html" style="position:fixed;top:12px;right:24px;width:360px;height:660px;border:0;
    border-radius:12px;background:#fff;box-shadow:0 18px 50px -12px rgba(0,0,0,.45)"></iframe>`);
}

const DEMO_PAGES = { [SHOP]: shopPage, [INVEST]: investPage, [DEAL]: dealPage };

const VERSION = manifest("chrome", API_BASE).version;

/** A stand-in for the chrome API the extension's pages use, in the page; i18n reads `messages`. */
const chromeStub = (messages, tabUrl) => `
  const messageFrom = ${messageFrom};
  const messages = ${JSON.stringify(messages)};
  window.chrome = {
    i18n: { getMessage: (key, subs) => messageFrom(messages, key, subs) },
    tabs: { query: async () => [{ url: ${JSON.stringify(tabUrl)} }], getCurrent: async () => ({ id: 1 }) },
    // Site access granted, as it must be for the banner and guard in the other shots: the popup says "on".
    permissions: { contains: async () => true, request: async () => true, remove: async () => true },
    runtime: { sendMessage: async () => ({ wallet: false }), getManifest: () => ({ version: ${JSON.stringify(VERSION)} }) },
  };`;

/** The analyze answer shown after "Send this site to JamBrowser". */
const ANALYSIS = { success: true, data: { label: "SUSPICIOUS", reasons: ["new_domain", "name_pattern_weak", "page_shop_scam"] } };

async function serve(context, feed) {
  const key = `export const JAM_KEY = ${JSON.stringify(trustedKey(feed.publicPem))};\n`;
  await context.route(`${EXT}**`, async (route) => {
    const path = new URL(route.request().url()).pathname.slice(1);
    if (path === "key.js") return route.fulfill({ contentType: "text/javascript", body: key });
    const type = path.endsWith(".js") ? "text/javascript" : path.endsWith(".css") ? "text/css" : "text/html";
    return route.fulfill({ contentType: type, body: await readFile(new URL(path, SRC)) });
  });
  await context.route(`${API_BASE}/**`, (route) => {
    const url = route.request().url();
    if (url.includes("/bloom")) return route.fulfill({ body: feed.bloom });
    const body = url.includes("/analyze") ? ANALYSIS : { success: true, data: { matches: [] } };
    return route.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
  });
}

async function servePages(context, lang) {
  for (const [site, render] of Object.entries(DEMO_PAGES))
    await context.route(`${site}**`, (route) => route.fulfill({ contentType: "text/html", body: render(lang) }));
}

/** The banner and guard as the background injects them, with text from `messages`. */
async function injectGuard(tab, messages, site) {
  globalThis.chrome = { i18n: { getMessage: (key, subs) => messageFrom(messages, key, subs) } };
  const view = bannerView({ label: "SUSPICIOUS" }, site);
  delete globalThis.chrome;
  await tab.addScriptTag({ content: await readFile(new URL("guard.js", SRC), "utf8") });
  await tab.evaluate(showBanner, view);
  await tab.evaluate((v) => window.jamGuard.install(v), view);
  await tab.waitForSelector("#jam-suspicious-banner", { state: "attached" });
}

const SHOOT = {
  async warning(tab, shot) {
    const query = new URLSearchParams({ u: `${shot.site}checkout`, l: "DANGEROUS", s: "tw165,jam-review" });
    await tab.goto(`${EXT}warning.html?${query}`);
    await tab.waitForFunction(() => document.getElementById("why").textContent.length > 0);
  },
  async card(tab, shot, messages) {
    await tab.goto(shot.site);
    await injectGuard(tab, messages, shot.site);
    await tab.click("#card");
    await tab.waitForSelector("#jam-guard", { state: "attached" });
  },
  async line(tab, shot, messages) {
    await tab.goto(shot.site);
    await injectGuard(tab, messages, shot.site);
    await tab.click("#line");
    await tab.waitForSelector("#jam-guard", { state: "attached" });
  },
  async popup(tab, shot) {
    await tab.goto(shot.site);
    const popup = tab.frameLocator("#popup");
    await popup.locator("#analyze-btn").click();
    await popup.locator("#analyze-btn").waitFor({ state: "hidden" }); // the popup hides it once the answer is shown
  },
};

async function shootLocale(browser, lang, feed, outDir) {
  const messages = JSON.parse(await readFile(new URL(`_locales/${lang}/messages.json`, SRC), "utf8"));
  await mkdir(`${outDir}/${lang}`, { recursive: true });
  for (const shot of shotPlan()) {
    const context = await browser.newContext({ viewport: SHOT_SIZE, deviceScaleFactor: 1, colorScheme: SCHEME });
    await context.addInitScript({ content: chromeStub(messages, shot.site) });
    await serve(context, feed);
    await servePages(context, lang);
    const tab = await context.newPage();
    await SHOOT[shot.kind](tab, shot, messages);
    await tab.screenshot({ path: `${outDir}/${lang}/${shot.file}` });
    await context.close();
  }
}

async function main() {
  const outDir = process.argv[2] ?? fileURLToPath(new URL("shots", import.meta.url));
  const feed = await makeFeed(await mkdtemp(`${tmpdir()}/jam-shots-`), ["http://listed.example/"]);
  const { chromium } = await import(process.env.PLAYWRIGHT_MODULE ?? "playwright");
  const browser = await chromium.launch();
  try {
    for (const lang of LOCALES) await shootLocale(browser, lang, feed, outDir);
  } finally {
    await browser.close();
  }
  process.stdout.write(`store screenshots in ${outDir}/{${LOCALES.join(",")}}\n`);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main();
