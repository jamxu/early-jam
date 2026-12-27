// The interaction guard in a real page (roadmap batch G): a suspicious page is never blocked, but typing a
// password, sending a form, opening a LINE add-friend link or copying a wallet address asks first.
// Needs Playwright's Chromium; where it cannot start (the node CI image), every test here is skipped.

import { readFile } from "node:fs/promises";
import { after, describe, test } from "node:test";
import assert from "node:assert/strict";

import { messageFrom } from "../extension/src/i18n.js";
import { bannerView, hookClipboard } from "../extension/src/respond.js";

/** English interface text, as chrome.i18n gives it in an English browser. */
const EN = JSON.parse(await readFile(new URL("../extension/src/_locales/en/messages.json", import.meta.url), "utf8"));
globalThis.chrome = { i18n: { getMessage: (key, subs) => messageFrom(EN, key, subs) } };

const GUARD = await readFile(new URL("../extension/src/guard.js", import.meta.url), "utf8");
const HOST = "scam.test";
const PAGE = `<!doctype html><title>shop</title><h1>Checkout</h1>
<form action="/send" method="post"><input id="user" name="user"><input id="pw" type="password" name="pw">
<input id="card" autocomplete="cc-number"><input id="plain" name="note"><button id="go">Pay</button></form>
<a id="line" href="https://line.me/ti/p/~scam01">Add us on LINE</a> <a id="other" href="/about">About</a>
<p id="addr">bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq</p>
<input id="addr-field" value="bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq" readonly>
<button id="copy-btn" type="button" onclick="navigator.clipboard.writeText('bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq').catch(() => {})">Copy</button>`;
const COPY_EVENT = "jam-copy-page-test";

async function launch() {
  try {
    const { chromium } = await import("playwright");
    return await chromium.launch();
  } catch { return null; }
}

const browser = await launch();
const skip = browser ? false : "Playwright Chromium is not available here";

async function openPage({ host = HOST, wallet = false, before } = {}) {
  const page = await browser.newPage();
  const requests = [];
  await page.route("**/*", (route) => {
    requests.push(`${route.request().method()} ${route.request().url()}`);
    return route.fulfill({ contentType: "text/html", body: PAGE });
  });
  await page.goto(`https://${HOST}/checkout`);
  await page.evaluate((w) => { window.chrome = { runtime: { sendMessage: async () => ({ wallet: w }) } }; }, wallet);
  if (before) await page.evaluate(before);
  await page.addScriptTag({ content: GUARD });
  const view = { ...bannerView({ label: "SUSPICIOUS" }, `https://${host}/`), copyEvent: COPY_EVENT };
  await page.evaluate((v) => window.jamGuard.install(v), view);
  await page.evaluate(`(${hookClipboard})(${JSON.stringify(COPY_EVENT)})`);
  return { page, requests };
}

const asking = (page) => page.locator("#jam-guard").count().then((n) => n === 1);
const closed = (page) => page.waitForSelector("#jam-guard", { state: "detached" });
const focused = (page) => page.evaluate(() => document.activeElement?.id ?? "");
const copyAddress = async (page) => {
  await page.locator("#addr").selectText();
  await page.evaluate(() => document.execCommand("copy"));
};
/** "Go back" has the focus when the dialog opens; Tab moves to "Continue anyway". */
const goOn = async (page) => { await page.keyboard.press("Tab"); await page.keyboard.press("Enter"); };

describe("interaction guard in a page", { skip }, () => {
  after(() => browser?.close());

  test("the page is not blocked and nothing asks before an interaction", async () => {
    const { page } = await openPage();
    assert.equal(await page.locator("h1").textContent(), "Checkout");
    assert.equal(await asking(page), false);
    await page.click("#plain");
    assert.equal(await asking(page), false, "an ordinary field does not ask");
    await page.close();
  });

  test("a password field asks first; Go back leaves it, Continue lets the user type", async () => {
    const { page } = await openPage();
    await page.click("#pw");
    assert.equal(await asking(page), true);
    await page.keyboard.press("Escape");
    await closed(page);
    assert.notEqual(await focused(page), "pw");
    await page.click("#pw");
    await goOn(page);
    await closed(page);
    await page.waitForFunction(() => document.activeElement?.id === "pw");
    await page.click("#user");
    await page.click("#pw");
    assert.equal(await asking(page), false, "asks once per page");
    await page.close();
  });

  test("a password field that already has the focus when the guard starts asks at once", async () => {
    const { page } = await openPage({ before: () => document.getElementById("pw").focus() });
    assert.equal(await asking(page), true);
    await page.close();
  });

  test("a page that removes the dialog does not leave the guard stuck", async () => {
    const { page } = await openPage();
    await page.click("#pw");
    await page.evaluate(() => document.getElementById("jam-guard").remove());
    await page.click("#card");
    assert.equal(await asking(page), true, "the next field still asks");
    await page.close();
  });

  test("a page that refocuses the field when it loses focus does not break the guard", async () => {
    const { page } = await openPage({ before: () => document.getElementById("pw").addEventListener("blur", (e) => e.target.focus()) });
    await page.click("#pw");
    assert.equal(await asking(page), true);
    await page.close();
  });

  test("a middle click on a LINE link asks too", async () => {
    const { page } = await openPage();
    await page.click("#line", { button: "middle" });
    assert.equal(await asking(page), true);
    await page.close();
  });

  test("a card field asks first", async () => {
    const { page } = await openPage();
    await page.click("#card");
    assert.equal(await asking(page), true);
    await page.close();
  });

  test("a typed card number asks even in an unlabelled field", async () => {
    const { page } = await openPage();
    await page.click("#plain");
    await page.keyboard.type("4111111111111111");
    assert.equal(await asking(page), true);
    await page.close();
  });

  test("sending a form waits for the user, then goes through", async () => {
    const { page, requests } = await openPage();
    await page.click("#go");
    assert.equal(await asking(page), true);
    assert.ok(!requests.some((r) => r.startsWith("POST")));
    await Promise.all([page.waitForURL("**/send"), goOn(page)]);
    assert.ok(requests.includes(`POST https://${HOST}/send`));
    await page.close();
  });

  test("a LINE add-friend link asks first; other links do not", async () => {
    const { page } = await openPage();
    await page.click("#line");
    assert.equal(await asking(page), true);
    assert.equal(new URL(page.url()).host, HOST);
    await Promise.all([page.waitForURL("https://line.me/**"), goOn(page)]);
    await page.close();
    const other = await openPage();
    await Promise.all([other.page.waitForURL("**/about"), other.page.click("#other")]);
    await other.page.close();
  });

  test("copying an address the extension recognises as a wallet shows a notice", async () => {
    const { page } = await openPage({ wallet: true });
    await copyAddress(page);
    await page.waitForSelector("#jam-guard", { state: "attached" });
    await page.close();
  });

  test("copying a wallet address selected inside a text field shows a notice", async () => {
    const { page } = await openPage({ wallet: true });
    await page.locator("#addr-field").focus();
    await page.evaluate(() => { document.activeElement.select(); document.execCommand("copy"); });
    await page.waitForSelector("#jam-guard", { state: "attached" });
    await page.close();
  });

  test("a page's Copy button that writes a wallet address to the clipboard shows a notice", async () => {
    const { page, requests } = await openPage({ wallet: true });
    await page.click("#copy-btn");
    await page.waitForSelector("#jam-guard", { state: "attached" });
    assert.equal(requests.length, 1, "only the page itself was loaded");
    await page.close();
  });

  test("injected again with a new event name, the Copy button still reaches the guard", async () => {
    const { page } = await openPage({ wallet: true });
    const view = { ...bannerView({ label: "SUSPICIOUS" }, `https://${HOST}/`), copyEvent: "jam-copy-again" };
    await page.evaluate((v) => window.jamGuard.install(v), view);
    await page.evaluate(`(${hookClipboard})("jam-copy-again")`);
    await page.click("#copy-btn");
    await page.waitForSelector("#jam-guard", { state: "attached" });
    await page.close();
  });

  test("a Copy button with text that is not a wallet shows nothing", async () => {
    const { page } = await openPage({ wallet: false });
    await page.click("#copy-btn");
    await page.evaluate(() => new Promise((r) => setTimeout(r, 50)));
    assert.equal(await asking(page), false);
    await page.close();
  });

  test("copying text that is not a wallet shows nothing", async () => {
    const { page } = await openPage({ wallet: false });
    await copyAddress(page);
    await page.evaluate(() => new Promise((r) => setTimeout(r, 50)));
    assert.equal(await asking(page), false);
    await page.close();
  });

  test("on another site's page the guard does nothing", async () => {
    const { page } = await openPage({ host: "other.test" });
    await page.click("#pw");
    assert.equal(await asking(page), false);
    await page.close();
  });

  test("checking the page sends nothing over the network", async () => {
    const { page, requests } = await openPage({ wallet: true });
    const before = requests.length;
    await page.click("#pw");
    await page.keyboard.press("Escape");
    await closed(page);
    await copyAddress(page);
    await page.waitForSelector("#jam-guard", { state: "attached" });
    assert.equal(requests.length, before);
    await page.close();
  });
});
