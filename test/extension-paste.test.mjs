import { describe, test } from "node:test";
import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";

import { checkPasted, pastedKeys } from "../extension/src/decide.js";
import { buildBloom } from "../shared/bloom.js";
import { sha256Hex } from "../shared/hash.js";

async function setup(key) {
  const hash = await sha256Hex(key);
  const calls = [];
  const lookup = async (prefixes) => {
    calls.push(prefixes);
    return [{ key_hash: hash, label: "DANGEROUS", status: "ACTIVE", sources: ["165"] }];
  };
  return { deps: { bloom: buildBloom([hash]), lookup }, calls };
}

describe("popup paste check", () => {
  test("reads a web address, a phone number and a LINE ID", () => {
    assert.deepEqual(pastedKeys("https://pay.scam-shop.test/x?a=1"), ["domain:pay.scam-shop.test", "domain:scam-shop.test"]);
    assert.deepEqual(pastedKeys(" 0912-345-678 "), ["phone:+886912345678"]);
    assert.deepEqual(pastedKeys("@abc123"), ["line:abc123"]);
    assert.deepEqual(pastedKeys("line:@abc123"), ["line:abc123"]);
  });

  test("returns null for text it cannot read", () => {
    for (const text of ["", "   ", "hello world", "ftp://x.com"]) assert.equal(pastedKeys(text), null, text);
  });

  test("warns about a listed phone number", async () => {
    const { deps } = await setup("phone:+886912345678");
    const result = await checkPasted("0912 345 678", deps);
    assert.equal(result.verdict, "warn");
    assert.equal(result.match.label, "DANGEROUS");
  });

  test("warns about a listed LINE ID", async () => {
    const { deps } = await setup("line:abc123");
    assert.equal((await checkPasted("@abc123", deps)).verdict, "warn");
  });

  test("sends nothing when the bloom filter has no hit", async () => {
    const { deps, calls } = await setup("domain:scam-shop.test");
    assert.equal((await checkPasted("https://example.org/", deps)).verdict, "safe");
    assert.equal(calls.length, 0);
  });

  test("sends only hash prefixes, never the pasted text", async () => {
    const { deps, calls } = await setup("domain:scam-shop.test");
    await checkPasted("https://scam-shop.test/", deps);
    assert.equal(calls.length, 1);
    assert.ok(calls[0].every((p) => /^[0-9a-f]{8}$/.test(p)));
    assert.ok(!JSON.stringify(calls).includes("scam"));
  });

  test("unreadable text is skipped without a lookup", async () => {
    const { deps, calls } = await setup("domain:scam-shop.test");
    assert.equal((await checkPasted("hello world", deps)).verdict, "skip");
    assert.equal(calls.length, 0);
  });

  test("the popup has the paste box and uses checkPasted", async () => {
    const html = await readFile(new URL("../extension/src/popup.html", import.meta.url), "utf8");
    const js = await readFile(new URL("../extension/src/popup.js", import.meta.url), "utf8");
    assert.match(html, /id="paste-input"/);
    assert.match(html, /id="paste-btn"/);
    assert.match(js, /checkPasted\(/);
  });
});
