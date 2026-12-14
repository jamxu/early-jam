import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { keyId, newKeyPair, signEpoch, signText, signingKeyFromEnv, verifyText } from "../tools/signing.mjs";

describe("signing", () => {
  const { privateB64, publicPem } = newKeyPair();

  test("a signature verifies with the public key and fails for other text", () => {
    const key = signingKeyFromEnv({ JAM_SIGNING_KEY: privateB64 });
    const sig = signText(key, "jam-flags/1|2026-12-13|ab|3");
    assert.equal(verifyText(publicPem, "jam-flags/1|2026-12-13|ab|3", sig), true);
    assert.equal(verifyText(publicPem, "jam-flags/1|2026-12-13|ab|4", sig), false);
  });

  test("the private key is plain base64, so it fits a masked GitLab variable", () => {
    assert.match(privateB64, /^[A-Za-z0-9+/=]+$/);
  });

  test("no key in the environment gives null, not an error", () => {
    assert.equal(signingKeyFromEnv({}), null);
  });

  test("a broken key is an error that does not echo the variable", () => {
    assert.throws(() => signingKeyFromEnv({ JAM_SIGNING_KEY: "c2VjcmV0LXZhbHVl" }), (e) => !e.message.includes("c2VjcmV0"));
  });

  test("the key id is the same for the same public key and 16 hex characters", () => {
    assert.match(keyId(publicPem), /^[0-9a-f]{16}$/);
    assert.equal(keyId(publicPem), keyId(publicPem));
    assert.notEqual(keyId(publicPem), keyId(newKeyPair().publicPem));
  });

  test("signEpoch signs the epoch statement, or gives null without a key", () => {
    const key = signingKeyFromEnv({ JAM_SIGNING_KEY: privateB64 });
    const root = "ab".repeat(32);
    const signed = signEpoch(key, { epoch: 12, root });
    assert.equal(signed.key_id, keyId(publicPem));
    assert.equal(verifyText(publicPem, `jam-epoch/1|12|${root}`, signed.signature), true);
    assert.equal(signEpoch(null, { epoch: 12, root }), null);
  });

  test("a bad signature string is false, not an error", () => {
    assert.equal(verifyText(publicPem, "x", "not base64!"), false);
  });
});
