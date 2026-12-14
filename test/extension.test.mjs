import { describe, test } from "node:test";
import assert from "node:assert/strict";

import { checkUrl, isWarning } from "../extension/src/decide.js";
import { manifest } from "../extension/build.mjs";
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

  test("skips non-web pages", async () => {
    const { deps, calls } = await setup();
    for (const url of ["chrome://extensions", "about:blank", "file:///tmp/x.html"]) {
      assert.equal((await checkUrl(url, deps)).verdict, "skip", url);
    }
    assert.equal(calls.length, 0);
  });
});

describe("extension manifest", () => {
  const API = "https://example.supabase.co/functions/v1";

  test("asks only for what the page check needs", () => {
    for (const browser of ["chrome", "firefox"]) {
      const m = manifest(browser, API);
      assert.equal(m.manifest_version, 3);
      assert.deepEqual(m.permissions.sort(), ["activeTab", "storage", "webNavigation"], browser);
      assert.deepEqual(m.host_permissions, ["https://example.supabase.co/*"], browser);
      assert.equal(m.web_accessible_resources, undefined, browser);
    }
  });

  test("uses each browser's background format", () => {
    assert.equal(manifest("chrome", API).background.service_worker, "background.js");
    const firefox = manifest("firefox", API);
    assert.deepEqual(firefox.background.scripts, ["background.js"]);
    assert.ok(firefox.browser_specific_settings.gecko.id);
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
