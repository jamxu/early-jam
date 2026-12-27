// End-to-end check of the suspicious-site banner and interaction guard in the unpacked Chromium build.
// Self-contained: a throwaway Ed25519 key signs a one-site bloom, a local fake API answers every lookup
// SUSPICIOUS, and the built manifest gets site access as if the user had granted it in the popup.
// Needs Playwright (not a project dependency):
//   PLAYWRIGHT_MODULE=/path/to/node_modules/playwright/index.mjs npm run e2e:guard -- [screenshot-dir]
// The run builds dist/ against the fake API and key, then rebuilds it for production.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtemp, readFile, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";
import { makeFeed } from "./test-feed.mjs";
import { parseWallet } from "./src/shared/wallet.js";

const PAGE_PORT = 8791;
const API_PORT = 8792;
const SITE = "guard-check-demo.com";
const ADDRESS = "0x52908400098527886E0F7030069857D2E4169EE7";
const DIST = fileURLToPath(new URL("dist/chrome", import.meta.url));
const BUILD = fileURLToPath(new URL("build.mjs", import.meta.url));
const [SHOTS] = process.argv.slice(2);
const seen = [];
// The interface language (JAM_LOCALE=zh-TW for Chinese). Chromium on macOS ignores it and follows the system language.
const LOCALE = process.env.JAM_LOCALE ?? "en-US";

const PAGE = `<!doctype html><title>Login</title><h1>Member login</h1>
<form action="/send" method="post"><input id="pw" type="password" name="pw"><button id="go">Sign in</button></form>
<a id="line" href="https://line.me/ti/p/~demo01">Add us on LINE</a><p id="addr">${ADDRESS}</p>
<button id="copy-btn" type="button" onclick="navigator.clipboard.writeText('${ADDRESS}').catch(() => {})">Copy</button>`;

function listen(port, handler) {
  return new Promise((resolve) => { const s = createServer(handler).listen(port, "127.0.0.1", () => resolve(s)); });
}

function fakeApi(feed) {
  return (req, res) => {
    seen.push(req.url);
    if (req.url.startsWith("/bloom")) return res.end(feed.bloom);
    const matches = feed.hashes.map((h) => ({ key_hash: h, status: "ACTIVE", label: "SUSPICIOUS", sources: ["jam-auto"] }));
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify({ success: true, data: { matches } }));
  };
}

function page(req, res) {
  seen.push(`PAGE ${req.method} ${req.url}`);
  res.setHeader("content-type", "text/html");
  res.end(PAGE);
}

async function build(feed) {
  execFileSync(process.execPath, [BUILD, "--api", `http://127.0.0.1:${API_PORT}`, "--key", feed.pem]);
  const manifest = JSON.parse(await readFile(`${DIST}/manifest.json`, "utf8"));
  const granted = { ...manifest, host_permissions: [...manifest.host_permissions, ...manifest.optional_host_permissions] };
  await writeFile(`${DIST}/manifest.json`, JSON.stringify(granted));
}

async function launch(chromium) {
  return chromium.launchPersistentContext(await mkdtemp(`${tmpdir()}/jam-e2e-guard-`), {
    channel: "chromium", locale: LOCALE,
    args: [`--disable-extensions-except=${DIST}`, `--load-extension=${DIST}`, `--lang=${LOCALE}`,
      "--host-resolver-rules=MAP * 127.0.0.1, EXCLUDE localhost",
      // The Clipboard API exists only on secure pages; the demo site is plain http.
      `--unsafely-treat-insecure-origin-as-secure=http://${SITE}:${PAGE_PORT}`],
  });
}

/** A fresh install fetches the bloom first; checking a page before that finishes would see no feed. */
async function waitForBloom(tab, timeoutMs = 20_000) {
  for (const start = Date.now(); Date.now() - start < timeoutMs; await tab.waitForTimeout(100)) {
    if (seen.some((u) => u.startsWith("/bloom"))) return tab.waitForTimeout(500);
  }
  assert.fail("the extension never downloaded the bloom");
}

async function expectPrompt(tab, act, shot) {
  await act();
  await tab.waitForSelector("#jam-guard", { state: "attached", timeout: 5000 });
  if (SHOTS && shot) await tab.screenshot({ path: `${SHOTS}/${shot}` });
  await tab.keyboard.press("Escape");
  await tab.waitForSelector("#jam-guard", { state: "detached" });
}

async function checkWallet(tab) {
  if (parseWallet(ADDRESS) === null) return; // the open-source build has no wallet support, so no notice
  await tab.locator("#addr").selectText();
  await tab.keyboard.press("ControlOrMeta+c");
  await tab.waitForSelector("#jam-guard", { state: "attached", timeout: 5000 });
  if (SHOTS) await tab.screenshot({ path: `${SHOTS}/guard-wallet.png` });
}

/** A page's own Copy button (navigator.clipboard.writeText) reaches the guard across worlds. The wallet
 * notice shows once per page, so this runs on a fresh load. */
async function checkCopyButton(tab) {
  if (parseWallet(ADDRESS) === null) return;
  await tab.goto(`http://${SITE}:${PAGE_PORT}/login`);
  await tab.waitForSelector("#jam-suspicious-banner", { state: "attached", timeout: 20_000 });
  await tab.click("#copy-btn");
  await tab.waitForSelector("#jam-guard", { state: "attached", timeout: 5000 });
  if (SHOTS) await tab.screenshot({ path: `${SHOTS}/guard-copy-button.png` });
}

async function checkPage(tab) {
  await tab.setViewportSize({ width: 1280, height: 800 });
  await waitForBloom(tab);
  await tab.goto(`http://${SITE}:${PAGE_PORT}/login`);
  await tab.waitForSelector("#jam-suspicious-banner", { state: "attached", timeout: 20_000 });
  assert.ok(!tab.url().includes("warning.html"), "a suspicious page must not be blocked");
  await expectPrompt(tab, () => tab.click("#pw"), "guard-password.png");
  await expectPrompt(tab, () => tab.click("#go"));
  assert.ok(!seen.some((u) => u.startsWith("PAGE POST")), "the form must be held until the user continues");
  await expectPrompt(tab, () => tab.click("#line"));
  await checkWallet(tab);
  await checkCopyButton(tab);
}

async function run(chromium) {
  const context = await launch(chromium);
  try {
    await checkPage(await context.newPage());
  } finally {
    await context.close();
  }
}

/** Rebuild for production without hiding the test's own error if the rebuild fails too. */
function restoreBuild() {
  try {
    execFileSync(process.execPath, [BUILD]);
  } catch (error) {
    process.stderr.write(`dist/ still holds the test build; run npm run extension by hand (${error.message})\n`);
    process.exitCode = 1;
  }
}

function assertPrivacy() {
  const apiCalls = seen.filter((u) => !u.startsWith("PAGE"));
  assert.ok(apiCalls.some((u) => u.startsWith("/lookup")), "the suspicious site was looked up");
  for (const url of apiCalls) {
    assert.ok(!url.includes("guard-check") && !url.includes(ADDRESS.slice(0, 8)), `request names the site or address: ${url}`);
    if (url.startsWith("/lookup")) assert.match(url, /^\/lookup\?p=[0-9a-f]{8}(&p=[0-9a-f]{8})*$/);
  }
  return apiCalls;
}

async function main() {
  const feed = await makeFeed(await mkdtemp(`${tmpdir()}/jam-e2e-key-`), [`http://${SITE}/`]);
  const servers = [await listen(PAGE_PORT, page), await listen(API_PORT, fakeApi(feed))];
  try {
    await build(feed);
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE ?? "playwright");
    await run(chromium);
    process.stdout.write(`extension guard e2e passed; API requests: ${JSON.stringify(assertPrivacy())}\n`);
  } finally {
    servers.forEach((s) => s.close());
    restoreBuild();
  }
}

await main();
