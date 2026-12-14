import { beforeEach, describe, test } from "node:test";
import assert from "node:assert/strict";

const T0 = Date.UTC(2026, 10, 26);
const TTL_MS = 5 * 60 * 1000;
const MATCHES = [{ key_hash: "ab".repeat(32), status: "ACTIVE" }];
let copy = 0;
let calls = [];

const freshApi = () => import(`../extension/src/api.js?copy=${++copy}`);

function reply(...bodies) {
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    const body = bodies.length > 1 ? bodies.shift() : bodies[0];
    return new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });
  };
}

const ok = { success: true, data: { matches: MATCHES } };

beforeEach(() => {
  calls = [];
});

describe("extension api lookup", () => {
  test("does not resend the same prefix set within five minutes, in any order", async () => {
    reply(ok);
    const api = await freshApi();
    assert.deepEqual(await api.lookup(["aaaaaaaa", "bbbbbbbb"], T0), MATCHES);
    assert.deepEqual(await api.lookup(["bbbbbbbb", "aaaaaaaa"], T0 + TTL_MS - 1), MATCHES);
    assert.equal(calls.length, 1);
  });

  test("asks again after five minutes", async () => {
    reply(ok);
    const api = await freshApi();
    await api.lookup(["aaaaaaaa"], T0);
    await api.lookup(["aaaaaaaa"], T0 + TTL_MS);
    assert.equal(calls.length, 2);
  });

  test("throws on a failed envelope and does not cache it", async () => {
    reply({ success: false, error: "boom" }, ok);
    const api = await freshApi();
    await assert.rejects(api.lookup(["aaaaaaaa"], T0), /boom/);
    assert.deepEqual(await api.lookup(["aaaaaaaa"], T0 + 1), MATCHES);
    assert.equal(calls.length, 2);
  });

  test("sends only p=<8 hex> parameters and no credentials", async () => {
    reply(ok);
    const api = await freshApi();
    await api.lookup(["0123abcd", "deadbeef"], T0);
    const params = [...new URL(calls[0].url).searchParams];
    assert.ok(params.length === 2 && params.every(([k, v]) => k === "p" && /^[0-9a-f]{8}$/.test(v)));
    assert.equal(calls[0].init.credentials, "omit");
  });
});
