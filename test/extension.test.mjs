import { describe, test } from "node:test";
import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";

import { checkUrl, isReportOnly, isWarning } from "../extension/src/decide.js";
import { manifest } from "../extension/build.mjs";
import { BLOOM_SOURCE } from "../extension/src/api.js";
import { JAM_KEY } from "../extension/src/key.js";
import { buildBloom } from "../shared/bloom.js";
import { sha256Hex } from "../shared/hash.js";

const LISTED_HOST = "scam-shop.test";

async function setup(match = {}) {
  const hash = await sha256Hex(`domain:${LISTED_HOST}`);
  const bloom = buildBloom([hash]);
  const calls = [];
  const lookup = async (prefixes) => {
    calls.push(prefixes);
    return [{ key_hash: hash, label: "DANGEROUS", status: "ACTIVE", sources: ["165"], ...match }];
  };
  return { deps: { bloom, lookup }, calls, hash };
}

describe("extension checkUrl", () => {
  test("warns about a listed domain and its subdomains", async () => {
    const { deps } = await setup();
    for (const url of [`https://${LISTED_HOST}/cart`, `http://pay.${LISTED_HOST}/`]) {
      const result = await checkUrl(url, deps);
      assert.equal(result.verdict, "warn", url);
      assert.deepEqual(result.match.sources, ["165"]);
    }
  });

  test("does not touch the network when the bloom filter has no hit", async () => {
    const { deps, calls } = await setup();
    const result = await checkUrl("https://example.org/", deps);
    assert.equal(result.verdict, "safe");
    assert.equal(calls.length, 0);
  });

  test("sends only 8-hex-character hash prefixes, never the host", async () => {
    const { deps, calls, hash } = await setup();
    await checkUrl(`https://${LISTED_HOST}/`, deps);
    assert.equal(calls.length, 1);
    assert.ok(calls[0].every((p) => /^[0-9a-f]{8}$/.test(p)));
    assert.ok(calls[0].includes(hash.slice(0, 8)));
    assert.ok(!JSON.stringify(calls).includes("scam"));
  });

  test("ignores entries that only share the prefix", async () => {
    const { deps } = await setup();
    const lookup = async () => [{ key_hash: "0".repeat(64), label: "DANGEROUS", status: "ACTIVE" }];
    const result = await checkUrl(`https://${LISTED_HOST}/`, { ...deps, lookup });
    assert.equal(result.verdict, "safe");
  });

  // www.novax-exchange.com (2026-12-25): the www entry was SUSPICIOUS from 165 reports, the parent DANGEROUS
  // from the 165 stop list, and the banner showed because the first match won.
  test("takes the most severe entry when the host and its parent are both listed", async () => {
    const parent = await sha256Hex(`domain:${LISTED_HOST}`);
    const www = await sha256Hex(`domain:www.${LISTED_HOST}`);
    const bloom = buildBloom([parent, www]);
    const entry = (key_hash, label, risk_score) => ({ key_hash, label, risk_score, status: "ACTIVE", sources: [] });
    const lookup = async () => [entry(www, "SUSPICIOUS", 50), entry(parent, "DANGEROUS", 75)];
    const result = await checkUrl(`https://www.${LISTED_HOST}/`, { bloom, lookup });
    assert.equal(result.match.label, "DANGEROUS");
    const reversed = async () => (await lookup()).reverse();
    assert.equal((await checkUrl(`https://www.${LISTED_HOST}/`, { bloom, lookup: reversed })).match.label, "DANGEROUS");
  });

  test("skips non-web pages", async () => {
    const { deps, calls } = await setup();
    for (const url of ["chrome://extensions", "about:blank", "file:///tmp/x.html"]) {
      assert.equal((await checkUrl(url, deps)).verdict, "skip", url);
    }
    assert.equal(calls.length, 0);
  });
});

describe("extension isReportOnly", () => {
  // okxroyal.com (2026-12-25): SUSPICIOUS only because of unadjudicated 165 reports, not Jam's own checks.
  test("is true when every source is an outside list, false once a Jam source is among them", () => {
    assert.equal(isReportOnly({ sources: ["tw165-invest"] }), true);
    assert.equal(isReportOnly({ sources: ["tw165-invest", "jam-auto"] }), false);
    assert.equal(isReportOnly({ sources: ["jam-linked"] }), false);
  });

  test("keeps Jam's own wording when sources are missing", () => {
    assert.equal(isReportOnly({ sources: [] }), false);
    assert.equal(isReportOnly({}), false);
  });
});

describe("extension manifest", () => {
  const API = "https://example.supabase.co/functions/v1";

  test("asks only for what the page check needs", () => {
    for (const browser of ["chrome", "firefox"]) {
      const m = manifest(browser, API);
      assert.equal(m.manifest_version, 3);
      assert.deepEqual(m.permissions.sort(), ["activeTab", "contextMenus", "scripting", "storage", "webNavigation"], browser);
      assert.deepEqual(m.host_permissions, ["https://example.supabase.co/*", "https://feed.jambrowser.com/*"], browser);
      assert.equal(m.web_accessible_resources, undefined, browser);
    }
  });

  test("uses the version in extension/version.txt for both browsers", async () => {
    const version = (await readFile(new URL("../extension/version.txt", import.meta.url), "utf8")).trim();
    assert.equal(manifest("chrome", API).version, version);
    assert.equal(manifest("firefox", API).version, version);
  });

  test("requires browsers whose WebCrypto verifies Ed25519 (the bloom signature)", () => {
    assert.equal(manifest("chrome", API).minimum_chrome_version, "137");
  });

  test("Firefox 140 is the minimum: it shows the built-in data collection consent", () => {
    assert.equal(manifest("firefox", API).browser_specific_settings.gecko.strict_min_version, "140.0");
  });

  test("uses each browser's background format", () => {
    assert.equal(manifest("chrome", API).background.service_worker, "background.js");
    const firefox = manifest("firefox", API);
    assert.deepEqual(firefox.background.scripts, ["background.js"]);
  });

  test("Firefox uses the permanent add-on id, not a personal address", () => {
    assert.equal(manifest("firefox", API).browser_specific_settings.gecko.id, "scam-jammer@jambrowser.com");
  });

  test("Firefox declares that a site hash prefix leaves the device (AMO requires the declaration)", () => {
    assert.deepEqual(manifest("firefox", API).browser_specific_settings.gecko.data_collection_permissions,
      { required: ["browsingActivity"] });
  });

  test("the Chrome manifest has no Firefox-only keys", () => {
    assert.equal(manifest("chrome", API).browser_specific_settings, undefined);
  });
});

describe("extension signing key", () => {
  test("the bloom is fetched from the API first and checked with the built-in key", () => {
    assert.match(BLOOM_SOURCE.urls[0], /\/functions\/v1\/bloom$/);
    assert.equal(BLOOM_SOURCE.key, JAM_KEY);
  });
});

describe("extension isWarning", () => {
  test("warns for active entries labelled suspicious, dangerous or critical", () => {
    assert.equal(isWarning({ label: "DANGEROUS", status: "ACTIVE" }), true);
    assert.equal(isWarning({ label: "CRITICAL", status: "ACTIVE" }), true);
    assert.equal(isWarning({ label: "SUSPICIOUS", status: "ACTIVE" }), true);
    assert.equal(isWarning({ label: "LOW_RISK", status: "ACTIVE" }), false);
    assert.equal(isWarning({ label: "DANGEROUS", status: "DELISTED" }), false);
    assert.equal(isWarning({ label: "DANGEROUS", status: "UNDER_REVIEW" }), false);
  });
});

describe("extension styles", () => {
  test("the hidden attribute wins over component display rules", async () => {
    // .btn sets display: inline-flex, which beat [hidden]: the popup's send button stayed on "Sending…".
    const css = await readFile(new URL("../extension/src/jam.css", import.meta.url), "utf8");
    assert.match(css, /\[hidden\]\s*\{\s*display:\s*none\s*!important;?\s*\}/);
  });

  test("popup and warning page carry the site's radar sweep, hidden from screen readers and still for reduced motion", async () => {
    const read = (f) => readFile(new URL(`../extension/src/${f}`, import.meta.url), "utf8");
    const radar = (html) => { const start = html.indexOf('<div class="radar'); return html.slice(start, html.indexOf("\n      </div>", start)); };
    for (const page of ["popup.html", "warning.html"]) {
      const html = await read(page);
      assert.match(html, /<div class="radar[^"]*" aria-hidden="true">/, page);
      assert.match(radar(html), /class="radar-sweep"/, page);
    }
    assert.match(radar(await read("warning.html")), /class="warn-mark"/, "the alert mark sits inside the radar");
    const css = await read("jam.css");
    assert.match(css, /\.radar-sweep\s*\{[^}]*animation:\s*sweep/);
    assert.match(css, /prefers-reduced-motion: reduce\)\s*\{\s*\.radar-sweep\s*\{\s*display:\s*none/);
    // popup.js sets these tone classes; the threat blip must light for both.
    const popup = await read("popup.js");
    for (const tone of ["is-danger", "is-caution"]) {
      assert.match(popup, new RegExp(`"${tone}"`), tone);
      assert.match(css, new RegExp(`\\.status\\.${tone} \\.blip\\.threat`), tone);
    }
  });
});

describe("extension icons", () => {
  const SIZES = [16, 32, 48, 128];
  const pngSize = (buf) => [buf.readUInt32BE(16), buf.readUInt32BE(20)];

  test("both manifests point the extension and its toolbar button at 16/32/48/128 icons", () => {
    const want = Object.fromEntries(SIZES.map((n) => [String(n), `icons/icon-${n}.png`]));
    for (const browser of ["chrome", "firefox"]) {
      const m = manifest(browser, "https://api.example/functions/v1");
      assert.deepEqual(m.icons, want, browser);
      assert.deepEqual(m.action.default_icon, want, browser);
    }
  });

  test("each icon is a PNG of its stated size in extension/src, so the build copies it", async () => {
    for (const n of SIZES) {
      const buf = await readFile(new URL(`../extension/src/icons/icon-${n}.png`, import.meta.url));
      assert.equal(buf.subarray(1, 4).toString(), "PNG", n);
      assert.deepEqual(pngSize(buf), [n, n], `icon-${n}.png`);
    }
  });
});
