// Graded warnings (roadmap batch G): human-confirmed or listed scams get the full warning page;
// sites flagged only by Jam's automatic checks (SUSPICIOUS) get a banner and a toolbar badge instead.

import { readFile } from "node:fs/promises";
import { describe, test } from "node:test";
import assert from "node:assert/strict";

import { actionFor } from "../extension/src/decide.js";
import { bannerView, dismiss, respond, resultUrl, showBanner, SITE_ORIGINS, wasDismissed } from "../extension/src/respond.js";
import { manifest } from "../extension/build.mjs";
import { messageFrom } from "../extension/src/i18n.js";

/** English interface text, as chrome.i18n gives it in an English browser. */
const EN = JSON.parse(await readFile(new URL("../extension/src/_locales/en/messages.json", import.meta.url), "utf8"));
globalThis.chrome = { i18n: { getMessage: (key, subs) => messageFrom(EN, key, subs) } };

const URL_ = "https://pay.scam-shop.test/cart?id=1";
const warn = (label) => ({ verdict: "warn", match: { label, status: "ACTIVE", sources: ["jam-auto"] } });

function fakeApi({ granted = false } = {}) {
  const calls = [];
  const record = (name) => async (...args) => { calls.push([name, ...args]); };
  return {
    calls,
    names: () => calls.map(([name]) => name),
    api: {
      tabs: { update: record("tabs.update") },
      action: { setBadgeText: record("badge"), setBadgeBackgroundColor: record("badgeColor") },
      permissions: { contains: async () => granted },
      scripting: { executeScript: record("inject") },
    },
  };
}

const run = (result, fake, dismissed = {}) =>
  respond({ tabId: 7, url: URL_, result, api: fake.api, warningUrl: () => "warning.html", dismissed });

describe("actionFor", () => {
  test("suspicious sites get a banner, confirmed and listed ones are blocked", () => {
    assert.equal(actionFor(warn("SUSPICIOUS")), "banner");
    assert.equal(actionFor(warn("DANGEROUS")), "block");
    assert.equal(actionFor(warn("CRITICAL")), "block");
    assert.equal(actionFor({ verdict: "safe" }), "none");
    assert.equal(actionFor({ verdict: "skip" }), "none");
  });
});

describe("respond", () => {
  test("a suspicious site never opens the full warning page", async () => {
    for (const granted of [false, true]) {
      const fake = fakeApi({ granted });
      await run(warn("SUSPICIOUS"), fake);
      assert.ok(!fake.names().includes("tabs.update"), `granted=${granted}`);
      assert.ok(fake.names().includes("badge"), `granted=${granted}`);
    }
  });

  test("without site access the page is left untouched and only the badge shows", async () => {
    const fake = fakeApi({ granted: false });
    await run(warn("SUSPICIOUS"), fake);
    assert.ok(!fake.names().includes("inject"));
    assert.deepEqual(fake.calls.find(([n]) => n === "badge")[1], { tabId: 7, text: "!" });
  });

  test("with site access the banner is injected into the main frame only", async () => {
    const fake = fakeApi({ granted: true });
    await run(warn("SUSPICIOUS"), fake);
    const [, options] = fake.calls.find(([n, o]) => n === "inject" && o.func === showBanner);
    assert.deepEqual(options.target, { tabId: 7 });
    assert.equal(options.func, showBanner);
    assert.equal(options.args[0].host, "pay.scam-shop.test");
  });

  test("a dismissed banner stays away for the same site in the same tab", async () => {
    const fake = fakeApi({ granted: true });
    await run(warn("SUSPICIOUS"), fake, dismiss({}, 7, "pay.scam-shop.test"));
    assert.ok(!fake.calls.some(([n, o]) => n === "inject" && o.func === showBanner));
    assert.ok(fake.names().includes("badge"));
  });

  test("dangerous sites still open the warning page and get no banner", async () => {
    const fake = fakeApi({ granted: true });
    await run(warn("DANGEROUS"), fake);
    assert.deepEqual(fake.calls.find(([n]) => n === "tabs.update").slice(1), [7, { url: "warning.html" }]);
    assert.ok(!fake.names().includes("inject"));
  });

  test("a clean page clears the badge left by an earlier suspicious page", async () => {
    const fake = fakeApi({ granted: true });
    await run({ verdict: "safe" }, fake);
    assert.deepEqual(fake.calls, [["badge", { tabId: 7, text: "" }]]);
  });

  test("an injection that fails before the page is ready does not throw", async () => {
    const fake = fakeApi({ granted: true });
    fake.api.scripting.executeScript = async () => { throw new Error("Frame with ID 0 is showing error page"); };
    await run(warn("SUSPICIOUS"), fake);
  });
});

describe("dismissal", () => {
  test("is per tab and per site, and does not change the stored map", () => {
    const before = {};
    const after = dismiss(before, 7, "a.test");
    assert.deepEqual(before, {});
    assert.equal(wasDismissed(after, 7, "a.test"), true);
    assert.equal(wasDismissed(after, 7, "b.test"), false);
    assert.equal(wasDismissed(after, 8, "a.test"), false);
  });
});

describe("bannerView", () => {
  test("links the report, where appeals are made, without sending the host to any server", () => {
    const view = bannerView(warn("SUSPICIOUS").match, URL_);
    assert.equal(view.host, "pay.scam-shop.test");
    assert.equal(view.resultUrl, "https://jambrowser.com/result.html#pay.scam-shop.test");
    assert.match(view.body, /automatic/i);
    assert.match(view.body, /not confirmed/i);
  });

  test("says another list has the site, not decided by Jam, when only outside lists carry it", () => {
    const view = bannerView({ label: "SUSPICIOUS", sources: ["tw165-invest"] }, URL_);
    assert.doesNotMatch(view.body, /automatic/i);
    assert.match(view.body, /on another list/i);
    assert.match(view.body, /not decided/i);
    assert.match(view.body, /Taiwan 165 investment scam reports/);
  });
});

describe("appeal links on the warning page and the popup", () => {
  const src = (name) => readFile(new URL(`../extension/src/${name}`, import.meta.url), "utf8");

  test("resultUrl keeps the host after #, so it never reaches a server", () => {
    assert.equal(resultUrl("a b.test"), "https://jambrowser.com/result.html#a%20b.test");
    assert.equal(resultUrl(""), "");
  });

  test("the warning page offers See why and Report a mistake, opened without a referrer", async () => {
    const html = await src("warning.html");
    for (const [id, key] of [["see-why", "bannerSeeWhy"], ["report", "bannerReport"]]) {
      const tag = html.match(new RegExp(`<a [^>]*id="${id}"[^>]*>`))?.[0] ?? "";
      assert.match(tag, new RegExp(`data-i18n="${key}"`), id);
      assert.match(tag, /target="_blank"/, id);
      assert.match(tag, /rel="noopener noreferrer"/, id);
    }
    const js = await src("warning.js");
    assert.match(js, /resultUrl\(hostOf\(target\)\)/);
  });

  test("the popup links a warned site to its result page", async () => {
    const tag = (await src("popup.html")).match(/<a [^>]*id="see-why"[^>]*>/)?.[0] ?? "";
    assert.match(tag, /data-i18n="bannerSeeWhy"/);
    assert.match(tag, /rel="noopener noreferrer"/);
    assert.match(tag, /hidden/);
    assert.match(await src("popup.js"), /resultUrl\(/);
  });
});

describe("showBanner", () => {
  test("builds the banner from text nodes only and is self-contained for injection", () => {
    const source = showBanner.toString();
    assert.ok(!/innerHTML|outerHTML|insertAdjacentHTML|document\.write/.test(source));
    assert.match(source, /attachShadow/);
    assert.ok(!/\bimport\b|\brequire\(/.test(source));
  });
});

describe("wiring", () => {
  const src = (name) => readFile(new URL(`../extension/src/${name}`, import.meta.url), "utf8");

  test("only respond() sends a tab to the warning page, and only for a block", async () => {
    const background = await src("background.js");
    assert.ok(!/tabs\.update/.test(background), "background.js must go through respond()");
    assert.match(background, /await answer\(tabId, url, await check\(url\)\)/);
    assert.match(background, /actionFor\(result\) !== "block"\) await answer/);
    assert.equal((await src("respond.js")).match(/tabs\.update/g).length, 1);
  });

  test("the banner checks it is on the flagged site before showing", () => {
    assert.match(showBanner.toString(), /location\.hostname !== view\.host/);
  });
});

describe("manifest for graded warnings", () => {
  test("site access is optional, so installing asks for nothing new", () => {
    for (const browser of ["chrome", "firefox"]) {
      const m = manifest(browser, "https://example.supabase.co/functions/v1");
      assert.deepEqual([...m.permissions].sort(), ["activeTab", "contextMenus", "scripting", "storage", "webNavigation"], browser);
      assert.deepEqual(m.host_permissions, ["https://example.supabase.co/*", "https://feed.jambrowser.com/*"], browser);
      assert.deepEqual(m.optional_host_permissions, SITE_ORIGINS, browser);
    }
  });
});

describe("popup layout in the site's style (2026-12-25)", () => {
  const src = (name) => readFile(new URL(`../extension/src/${name}`, import.meta.url), "utf8");

  test("the banner setting is a switch that reports its state, under a protection heading", async () => {
    const html = await src("popup.html");
    const tag = html.match(/<button [^>]*id="banner-btn"[^>]*>/)?.[0] ?? "";
    assert.match(tag, /role="switch"/);
    assert.match(tag, /aria-checked="false"/);
    assert.match(tag, /aria-labelledby="banner-state"/);
    assert.match(html, /data-i18n="popupProtection"/);
    const js = await src("popup.js");
    assert.match(js, /setAttribute\("aria-checked"/);
    // the label stays fixed: the state is announced once, by aria-checked
    assert.doesNotMatch(js, /\$\("banner-state"\)\.textContent/);
  });

  test("the switch asks for site access straight from the click, with nothing awaited first", async () => {
    const handler = (await src("popup.js")).match(/\$\("banner-btn"\)\.addEventListener\("click", \(\) => \{([\s\S]*?)\n  \}\);/)?.[1] ?? "";
    assert.match(handler, /chrome\.permissions\.request\(/);
    assert.doesNotMatch(handler, /await/);
  });

  test("sending the site is the main action, in the site's dark pill", async () => {
    const tag = (await src("popup.html")).match(/<button [^>]*id="analyze-btn"[^>]*>/)?.[0] ?? "";
    assert.match(tag, /class="btn btn-ink"/);
  });

  test("the footer links the site and the privacy policy without a referrer", async () => {
    const html = await src("popup.html");
    for (const href of ["https://jambrowser.com/", "https://jambrowser.com/privacy"]) {
      const tag = html.match(new RegExp(`<a [^>]*href="${href}"[^>]*>`))?.[0] ?? "";
      assert.match(tag, /rel="noopener noreferrer"/, href);
    }
  });

  test("a site not on the list is shown in a neutral tone, never green like a safe verdict", async () => {
    assert.doesNotMatch(await src("jam.css"), /\.is-safe/);
    assert.doesNotMatch(await src("popup.js"), /is-safe/);
  });
});
