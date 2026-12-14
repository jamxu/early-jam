import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { OTS_MAGIC, otsDigest, otsFile, stampOts, stampTsa, tsQuery, tsrHasDigest, tsrStatus } from "../tools/timestamp.mjs";

const digest = new Uint8Array(32).fill(7);
const pending = (tag) => Uint8Array.from([0xf0, 0x10, ...new Uint8Array(16).fill(tag), 0x08, 0x00, 1, 2, 3]);
const response = (body, ok = true) => ({ ok, status: ok ? 200 : 500, arrayBuffer: async () => body.buffer });

describe("OpenTimestamps file", () => {
  test("one calendar: header, version, sha256 op, the digest, then the calendar's answer", () => {
    const file = otsFile(digest, [pending(1)]);
    assert.deepEqual([...file.subarray(0, OTS_MAGIC.length)], [...OTS_MAGIC]);
    assert.deepEqual([...file.subarray(OTS_MAGIC.length, OTS_MAGIC.length + 2)], [0x01, 0x08]);
    assert.deepEqual([...otsDigest(file)], [...digest]);
    assert.deepEqual([...file.subarray(file.length - pending(1).length)], [...pending(1)]);
  });

  test("several calendars are joined as a fork (0xff before every branch but the last)", () => {
    const file = otsFile(digest, [pending(1), pending(2)]);
    const body = file.subarray(OTS_MAGIC.length + 2 + 32);
    assert.deepEqual([...body], [0xff, ...pending(1), ...pending(2)]);
  });

  test("otsDigest rejects other files", () => {
    assert.equal(otsDigest(new Uint8Array(80)), null);
  });

  test("stampOts keeps the calendars that answered and gives null when none did", async () => {
    const calls = [];
    const fetch = async (url, init) => {
      calls.push([url, init.method, init.body.length]);
      return url.includes("bad") ? response(new Uint8Array(), false) : response(pending(3));
    };
    const file = await stampOts(digest, { fetch, calendars: ["https://good.example", "https://bad.example"] });
    assert.deepEqual(calls[0], ["https://good.example/digest", "POST", 32]);
    assert.deepEqual([...file.subarray(OTS_MAGIC.length + 34)], [...pending(3)]);
    assert.equal(await stampOts(digest, { fetch, calendars: ["https://bad.example"] }), null);
    assert.equal(await stampOts(digest, { fetch: async () => { throw new Error("offline"); }, calendars: ["https://x"] }), null);
  });
});

describe("RFC 3161", () => {
  test("the request is DER with version 1, sha256 and the digest, a nonce and certReq", () => {
    const der = tsQuery(digest, Uint8Array.from([0x80, 1, 2, 3, 4, 5, 6, 7]));
    assert.equal(der[0], 0x30);
    assert.equal(der[1], der.length - 2);
    const hex = Buffer.from(der).toString("hex");
    assert.ok(hex.startsWith("3", 0) && hex.includes("020101"), "version 1");
    assert.ok(hex.includes("0609608648016503040201"), "sha256 oid");
    assert.ok(hex.includes(`0420${"07".repeat(32)}`), "digest");
    assert.ok(hex.includes("0209008001020304050607"), "nonce kept positive");
    assert.ok(hex.endsWith("0101ff"), "certReq true");
  });

  test("the default nonce is a minimal DER INTEGER (no needless leading zero byte)", () => {
    for (let i = 0; i < 300; i++) {
      const hex = Buffer.from(tsQuery(digest)).toString("hex");
      const nonce = hex.slice(hex.indexOf(`0420${"07".repeat(32)}`) + 68, hex.length - 6);
      assert.equal(nonce.slice(0, 2), "02");
      const body = nonce.slice(4);
      assert.ok(!(body.startsWith("00") && parseInt(body.slice(2, 4), 16) < 0x80), body);
    }
  });

  const tsr = (status, token = []) => {
    const info = [0x30, 3, 0x02, 0x01, status];
    const body = [...info, ...token];
    return Uint8Array.from([0x30, body.length, ...body]);
  };

  test("tsrStatus reads the PKI status; bad bytes give null", () => {
    assert.equal(tsrStatus(tsr(0)), 0);
    assert.equal(tsrStatus(tsr(2)), 2);
    assert.equal(tsrStatus(Uint8Array.from([1, 2])), null);
  });

  test("tsrHasDigest finds the digest inside the token", () => {
    const token = [0x04, 32, ...digest];
    assert.equal(tsrHasDigest(tsr(0, token), digest), true);
    assert.equal(tsrHasDigest(tsr(0), digest), false);
  });

  test("stampTsa takes the first service that grants a token with the digest", async () => {
    const granted = tsr(0, [0x04, 32, ...digest]);
    const fetch = async (url, init) => {
      assert.equal(init.headers["content-type"], "application/timestamp-query");
      return url.includes("refuses") ? response(tsr(2)) : response(granted);
    };
    assert.deepEqual([...await stampTsa(digest, { fetch, urls: ["https://refuses.example", "https://ok.example"] })], [...granted]);
    assert.equal(await stampTsa(digest, { fetch, urls: ["https://refuses.example"] }), null);
  });
});
