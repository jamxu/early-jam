import { beforeEach, describe, test } from "node:test";
import assert from "node:assert/strict";

import { createPublicKey } from "node:crypto";

import { bloomHas, buildBloom, encodeBloom } from "../shared/bloom.js";
import { sha256Hex } from "../shared/hash.js";
import { bloomStatement, payloadDigest, wrapFeed } from "../shared/signedfeed.js";
import { keyId, newKeyPair, signText, signingKeyFromEnv } from "../tools/signing.mjs";

const URL_ = "https://api.test/bloom";
const MIRROR = "https://mirror.test/bloom.bin";

function keyFixture() {
  const { privateB64, publicPem } = newKeyPair();
  const spki = createPublicKey(publicPem).export({ type: "spki", format: "der" }).toString("base64");
  return { privateKey: signingKeyFromEnv({ JAM_SIGNING_KEY: privateB64 }), trusted: { id: keyId(publicPem), spki } };
}
const JAM = keyFixture();
const SOURCE = { urls: [URL_], key: JAM.trusted };
const HOUR_MS = 60 * 60 * 1000;
const T0 = Date.UTC(2026, 10, 26);
let copy = 0;
let calls = [];

// A fresh module copy simulates a restarted service worker: memory is gone, the Cache API is not.
const freshFeed = () => import(`../extension/src/feed.js?copy=${++copy}`);

function memoryCaches() {
  const store = new Map();
  return { open: async () => ({ match: async (u) => store.get(u)?.clone(), put: async (u, res) => void store.set(u, res) }) };
}

function serve(...responses) {
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return responses.length > 1 ? responses.shift() : responses[0];
  };
}

const bloomResponse = (bytes, etag = '"v1"') => new Response(bytes, { status: 200, headers: { etag } });
const status = (code) => new Response(null, { status: code });

async function signed(signer, epoch, payload) {
  const statement = bloomStatement({ epoch, sha256: await payloadDigest(payload) });
  const signature = new Uint8Array(Buffer.from(signText(signer.privateKey, statement), "base64"));
  return wrapFeed({ epoch, keyId: signer.trusted.id, signature, payload });
}

async function sample(text, { epoch = "10", signer = JAM } = {}) {
  const hash = await sha256Hex(text);
  return { hash, bytes: await signed(signer, epoch, encodeBloom(buildBloom([hash]))) };
}

beforeEach(() => {
  globalThis.caches = memoryCaches();
  calls = [];
});

describe("extension feed loadBloom", () => {
  test("downloads at most once an hour, even across a restart", async () => {
    const { hash, bytes } = await sample("domain:a.test");
    serve(bloomResponse(bytes));
    assert.ok(bloomHas(await (await freshFeed()).loadBloom(SOURCE, T0), hash));
    assert.ok(bloomHas(await (await freshFeed()).loadBloom(SOURCE, T0 + HOUR_MS - 1), hash));
    assert.equal(calls.length, 1);
  });

  test("after an hour sends If-None-Match and keeps the old file on 304", async () => {
    const { hash, bytes } = await sample("domain:b.test");
    serve(bloomResponse(bytes, '"etag-1"'), status(304));
    await (await freshFeed()).loadBloom(SOURCE, T0);
    const bloom = await (await freshFeed()).loadBloom(SOURCE, T0 + HOUR_MS);
    assert.equal(calls.length, 2);
    assert.equal(calls[1].init.headers["If-None-Match"], '"etag-1"');
    assert.ok(bloomHas(bloom, hash));
  });

  test("keeps the last good copy when a refresh fails", async () => {
    const { hash, bytes } = await sample("domain:c.test");
    serve(bloomResponse(bytes), status(500));
    await (await freshFeed()).loadBloom(SOURCE, T0);
    const bloom = await (await freshFeed()).loadBloom(SOURCE, T0 + HOUR_MS);
    assert.equal(calls.length, 2);
    assert.ok(bloomHas(bloom, hash));
  });

  test("throws when no download has ever succeeded", async () => {
    serve(status(500));
    const feed = await freshFeed();
    await assert.rejects(feed.loadBloom(SOURCE, T0), /bloom download failed: 500/);
  });

  test("a file with a bad signature is never used; the last good copy keeps protecting", async () => {
    const good = await sample("domain:good.test", { epoch: "10" });
    const forged = await sample("domain:forged.test", { epoch: "11", signer: keyFixture() });
    serve(bloomResponse(good.bytes), bloomResponse(forgedWithJamKeyId(forged.bytes)));
    await (await freshFeed()).loadBloom(SOURCE, T0);
    const bloom = await (await freshFeed()).loadBloom(SOURCE, T0 + HOUR_MS);
    assert.ok(bloomHas(bloom, good.hash));
    assert.ok(!bloomHas(bloom, forged.hash));
  });

  test("a bad signature with no earlier copy is an error, never an unchecked list", async () => {
    const forged = await sample("domain:forged.test", { signer: keyFixture() });
    serve(bloomResponse(forgedWithJamKeyId(forged.bytes)));
    await assert.rejects((await freshFeed()).loadBloom(SOURCE, T0), /bad signature/);
  });

  test("an unsigned file is rejected", async () => {
    serve(bloomResponse(encodeBloom(buildBloom([await sha256Hex("domain:plain.test")]))));
    await assert.rejects((await freshFeed()).loadBloom(SOURCE, T0), /not a signed Jam feed/);
  });

  test("an older epoch is rejected, so a mirror cannot roll the list back", async () => {
    const current = await sample("domain:new.test", { epoch: "12" });
    const old = await sample("domain:old.test", { epoch: "11" });
    serve(bloomResponse(current.bytes, '"a"'), bloomResponse(old.bytes, '"b"'));
    await (await freshFeed()).loadBloom(SOURCE, T0);
    const bloom = await (await freshFeed()).loadBloom(SOURCE, T0 + HOUR_MS);
    assert.ok(bloomHas(bloom, current.hash));
    assert.ok(!bloomHas(bloom, old.hash));
  });

  test("tries the mirrors in order when one fails or serves a bad file", async () => {
    const forged = await sample("domain:forged.test", { signer: keyFixture() });
    const good = await sample("domain:mirror.test");
    serve(status(503), bloomResponse(forgedWithJamKeyId(forged.bytes)), bloomResponse(good.bytes));
    const bloom = await (await freshFeed()).loadBloom({ urls: [URL_, MIRROR, `${MIRROR}?2`], key: JAM.trusted }, T0);
    assert.deepEqual(calls.map((c) => c.url), [URL_, MIRROR, `${MIRROR}?2`]);
    assert.ok(bloomHas(bloom, good.hash));
  });

  test("an unsigned or other-key copy left in the cache is replaced, not a permanent failure", async () => {
    const plain = encodeBloom(buildBloom([await sha256Hex("domain:old-prototype.test")]));
    const other = await sample("domain:old-key.test", { signer: keyFixture() });
    for (const stale of [plain, forgedWithJamKeyId(other.bytes), other.bytes]) {
      globalThis.caches = memoryCaches();
      await (await caches.open("jam-feed")).put(URL_, new Response(stale, { headers: { etag: '"old"', "x-fetched-at": String(T0) } }));
      const fresh = await sample("domain:fresh.test", { epoch: "3" });
      serve(bloomResponse(fresh.bytes, '"new"'));
      calls = [];
      const bloom = await (await freshFeed()).loadBloom(SOURCE, T0 + HOUR_MS);
      assert.ok(bloomHas(bloom, fresh.hash));
      assert.equal(calls[0].init.headers["If-None-Match"], undefined, "a rejected copy's ETag must not earn a 304");
    }
  });

  test("never sends credentials", async () => {
    const { bytes } = await sample("domain:d.test");
    serve(bloomResponse(bytes), status(304));
    await (await freshFeed()).loadBloom(SOURCE, T0);
    await (await freshFeed()).loadBloom(SOURCE, T0 + HOUR_MS);
    assert.ok(calls.every((c) => c.init.credentials === "omit"));
  });
});

/** A file signed by some other key, relabelled with Jam's key id: only the signature check can catch it. */
function forgedWithJamKeyId(bytes) {
  const out = bytes.slice();
  out.set(Uint8Array.from(JAM.trusted.id.match(/../g), (h) => parseInt(h, 16)), 13);
  return out;
}
