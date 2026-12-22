// End-to-end check of the unpacked Chromium build against the local Supabase functions.
// Every host resolves to a local dummy page; API calls pass through a recording proxy so the test can
// assert that no request ever names a visited host. Needs Playwright (not a project dependency):
//   PLAYWRIGHT_MODULE=/path/to/node_modules/playwright/index.mjs npm run e2e -- <listed-domain> [screenshot-dir]
//   JAM_API=https://<project>.supabase.co/functions/v1 …   # against production instead of local Supabase
//   JAM_PUBLIC_KEY=~/jam-dev/jam-signing.pub.pem …          # local Supabase: the key the local bloom was signed with
// The run builds dist/ against its recording proxy, then rebuilds it for the production API.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtemp } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";

const UPSTREAM = process.env.JAM_API ?? "http://127.0.0.1:55321/functions/v1";
const PAGE_PORT = 8791;
const PROXY_PORT = 8792;
const DIST = fileURLToPath(new URL("dist/chrome", import.meta.url));
const [LISTED, SHOTS] = process.argv.slice(2);
const seen = [];
// The interface language (JAM_LOCALE=zh-TW for Chinese). Chromium on macOS ignores it and follows the system language.
const LOCALE = process.env.JAM_LOCALE ?? "en-US";

function listen(port, handler) {
  return new Promise((resolve) => { const s = createServer(handler).listen(port, "127.0.0.1", () => resolve(s)); });
}

const dummyPage = (req, res) => res.end(`<!doctype html><title>${req.headers.host}</title><h1>page ${req.headers.host}</h1>`);

async function proxy(req, res) {
  seen.push(req.url);
  const upstream = await fetch(`${UPSTREAM}${req.url}`, { headers: { "if-none-match": req.headers["if-none-match"] ?? "" } });
  res.writeHead(upstream.status, { "content-type": upstream.headers.get("content-type") ?? "", etag: upstream.headers.get("etag") ?? "" });
  res.end(Buffer.from(await upstream.arrayBuffer()));
}

async function launch(chromium) {
  const context = await chromium.launchPersistentContext(await mkdtemp(`${tmpdir()}/jam-e2e-`), {
    channel: "chromium", locale: LOCALE,
    args: [`--disable-extensions-except=${DIST}`, `--load-extension=${DIST}`, `--lang=${LOCALE}`,
      "--host-resolver-rules=MAP * 127.0.0.1, EXCLUDE localhost"],
  });
  const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
  return { context, extensionId: new URL(worker.url()).host };
}

/** The redirect aborts the original navigation, so poll the URL instead of waiting for a load event. */
async function expectWarning(page, url, timeoutMs = 60_000) {
  await page.goto(url).catch(() => {});
  for (const start = Date.now(); Date.now() - start < timeoutMs; await page.waitForTimeout(250)) {
    if (page.url().includes("/warning.html")) return page.waitForLoadState().catch(() => {});
  }
  assert.fail(`no warning for ${url}; still at ${page.url()}`);
}

async function run(chromium) {
  const { context, extensionId } = await launch(chromium);
  const page = await context.newPage();
  await page.setViewportSize({ width: 1280, height: 800 });

  await page.goto(`http://example.org:${PAGE_PORT}/`);
  await page.waitForTimeout(3000); // give a wrong redirect time to happen
  assert.match(page.url(), /example\.org/, "a clean site must open normally");

  await expectWarning(page, `http://${LISTED}:${PAGE_PORT}/cart`);
  assert.ok(page.url().startsWith(`chrome-extension://${extensionId}/warning.html`));
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/warning-1280.png` });

  await page.click("#proceed"); // by id: the label follows the interface language
  await page.waitForURL(new RegExp(LISTED.replace(/\./g, "\\.")));

  await expectWarning(page, `http://shop.${LISTED}:${PAGE_PORT}/`);
  await page.setViewportSize({ width: 375, height: 812 });
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/warning-375.png` });
  await context.close();
}

function assertPrivacy() {
  const host = LISTED.split(".")[0];
  assert.ok(seen.some((u) => u.startsWith("/bloom")), "bloom filter downloaded");
  for (const url of seen) {
    assert.ok(!url.includes(host) && !url.includes("example"), `request names a host: ${url}`);
    if (url.startsWith("/lookup")) assert.match(url, /^\/lookup\?p=[0-9a-f]{8}(&p=[0-9a-f]{8})*$/);
  }
}

async function main() {
  assert.ok(LISTED, "usage: node extension/e2e.mjs <listed-domain> [screenshot-dir]");
  const key = process.env.JAM_PUBLIC_KEY ? ["--key", process.env.JAM_PUBLIC_KEY] : [];
  execFileSync(process.execPath, [fileURLToPath(new URL("build.mjs", import.meta.url)), "--api", `http://127.0.0.1:${PROXY_PORT}`, ...key]);
  const servers = [await listen(PAGE_PORT, dummyPage), await listen(PROXY_PORT, proxy)];
  try {
    const { chromium } = await import(process.env.PLAYWRIGHT_MODULE ?? "playwright");
    await run(chromium);
    assertPrivacy();
    process.stdout.write(`extension e2e passed; API requests: ${JSON.stringify(seen)}\n`);
  } finally {
    servers.forEach((s) => s.close());
    execFileSync(process.execPath, [fileURLToPath(new URL("build.mjs", import.meta.url))]);
  }
}

await main();
