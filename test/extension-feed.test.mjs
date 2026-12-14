import { beforeEach, describe, test } from "node:test";
import assert from "node:assert/strict";

import { bloomHas, buildBloom, encodeBloom } from "../shared/bloom.js";
import { sha256Hex } from "../shared/hash.js";

const URL_ = "https://api.test/bloom";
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

async function sample(text) {
  const hash = await sha256Hex(text);
  return { hash, bytes: encodeBloom(buildBloom([hash])) };
}

beforeEach(() => {
  globalThis.caches = memoryCaches();
  calls = [];
});

describe("extension feed loadBloom", () => {
  test("downloads at most once an hour, even across a restart", async () => {
    const { hash, bytes } = await sample("domain:a.test");
    serve(bloomResponse(bytes));
    assert.ok(bloomHas(await (await freshFeed()).loadBloom(URL_, T0), hash));
    assert.ok(bloomHas(await (await freshFeed()).loadBloom(URL_, T0 + HOUR_MS - 1), hash));
    assert.equal(calls.length, 1);
  });

  test("after an hour sends If-None-Match and keeps the old file on 304", async () => {
    const { hash, bytes } = await sample("domain:b.test");
    serve(bloomResponse(bytes, '"etag-1"'), status(304));
    await (await freshFeed()).loadBloom(URL_, T0);
    const bloom = await (await freshFeed()).loadBloom(URL_, T0 + HOUR_MS);
    assert.equal(calls.length, 2);
    assert.equal(calls[1].init.headers["If-None-Match"], '"etag-1"');
    assert.ok(bloomHas(bloom, hash));
  });

  test("keeps the last good copy when a refresh fails", async () => {
    const { hash, bytes } = await sample("domain:c.test");
    serve(bloomResponse(bytes), status(500));
    await (await freshFeed()).loadBloom(URL_, T0);
    const bloom = await (await freshFeed()).loadBloom(URL_, T0 + HOUR_MS);
    assert.equal(calls.length, 2);
    assert.ok(bloomHas(bloom, hash));
  });

  test("throws when no download has ever succeeded", async () => {
    serve(status(500));
    const feed = await freshFeed();
    await assert.rejects(feed.loadBloom(URL_, T0), /bloom download failed: 500/);
  });

  test("never sends credentials", async () => {
    const { bytes } = await sample("domain:d.test");
    serve(bloomResponse(bytes), status(304));
    await (await freshFeed()).loadBloom(URL_, T0);
    await (await freshFeed()).loadBloom(URL_, T0 + HOUR_MS);
    assert.ok(calls.every((c) => c.init.credentials === "omit"));
  });
});
