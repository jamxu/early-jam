import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { createPublicKey } from "node:crypto";

import { bloomStatement, payloadDigest, readFeed, verifyFeed, wrapFeed } from "../shared/signedfeed.js";
import { keyId, newKeyPair, signText, signingKeyFromEnv } from "../tools/signing.mjs";

const spkiB64 = (pem) => createPublicKey(pem).export({ type: "spki", format: "der" }).toString("base64");

function keyFixture() {
  const { privateB64, publicPem } = newKeyPair();
  return { privateKey: signingKeyFromEnv({ JAM_SIGNING_KEY: privateB64 }), trusted: { id: keyId(publicPem), spki: spkiB64(publicPem) } };
}

async function signed({ privateKey, trusted }, epoch, payload) {
  const statement = bloomStatement({ epoch, sha256: await payloadDigest(payload) });
  const signature = new Uint8Array(Buffer.from(signText(privateKey, statement), "base64"));
  return wrapFeed({ epoch, keyId: trusted.id, signature, payload });
}

const PAYLOAD = new TextEncoder().encode("JAMB-payload");

describe("signed feed", () => {
  const jam = keyFixture();

  test("a feed signed with the trusted key opens to its epoch and payload", async () => {
    const { epoch, payload } = await verifyFeed(await signed(jam, "41", PAYLOAD), jam.trusted);
    assert.equal(epoch, "41");
    assert.deepEqual(payload, PAYLOAD);
  });

  test("a changed payload byte is rejected", async () => {
    const bytes = await signed(jam, "41", PAYLOAD);
    bytes[bytes.length - 1] ^= 1;
    await assert.rejects(verifyFeed(bytes, jam.trusted), /bad signature/);
  });

  test("a changed epoch is rejected (the epoch is signed, so an old file cannot claim to be new)", async () => {
    const bytes = await signed(jam, "41", PAYLOAD);
    const tampered = wrapFeed({ ...readFeed(bytes), epoch: "42" });
    await assert.rejects(verifyFeed(tampered, jam.trusted), /bad signature/);
  });

  test("a feed signed by another key is rejected, even if it names the trusted key id", async () => {
    const other = keyFixture();
    const bytes = await signed({ privateKey: other.privateKey, trusted: jam.trusted }, "41", PAYLOAD);
    await assert.rejects(verifyFeed(bytes, jam.trusted), /bad signature/);
  });

  test("a feed naming another key id is rejected before checking the signature", async () => {
    const other = keyFixture();
    await assert.rejects(verifyFeed(await signed(other, "41", PAYLOAD), jam.trusted), /unknown key/);
  });

  test("an unsigned or truncated file is rejected", async () => {
    await assert.rejects(verifyFeed(PAYLOAD, jam.trusted), /not a signed Jam feed/);
    const bytes = await signed(jam, "41", PAYLOAD);
    await assert.rejects(verifyFeed(bytes.subarray(0, 40), jam.trusted), /not a signed Jam feed/);
  });

  test("the statement matches the other published statements' style", () => {
    assert.equal(bloomStatement({ epoch: "7", sha256: "ab" }), "jam-bloom/1|7|ab");
  });

  test("epochs beyond 2^53 survive the round trip", () => {
    const bytes = wrapFeed({ epoch: "9007199254740993", keyId: "00".repeat(8), signature: new Uint8Array(64), payload: PAYLOAD });
    assert.equal(readFeed(bytes).epoch, "9007199254740993");
  });
});
