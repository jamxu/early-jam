// Jam's publishing key (Ed25519): signs the daily flag commitment and every epoch root, and later
// the bloom filter (roadmap batch G). The private key lives only in the masked, protected GitLab
// variable JAM_SIGNING_KEY and in the maintainer's offline backup; the public key is published at
// jam-site/keys/jam-signing.pub.pem.
//   node tools/signing.mjs new <dir>   # writes <dir>/jam-signing.key (0600) and <dir>/jam-signing.pub.pem

import { createHash, createPrivateKey, createPublicKey, generateKeyPairSync, sign, verify } from "node:crypto";
import { writeFile } from "node:fs/promises";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { epochStatement } from "./commitment.mjs";

export function newKeyPair() {
  const { privateKey, publicKey } = generateKeyPairSync("ed25519");
  return {
    privateB64: privateKey.export({ type: "pkcs8", format: "der" }).toString("base64"),
    publicPem: publicKey.export({ type: "spki", format: "pem" }),
  };
}

/** The key from JAM_SIGNING_KEY, or null when it is not set. Errors never include the value. */
export function signingKeyFromEnv(env = process.env) {
  const b64 = env.JAM_SIGNING_KEY;
  if (!b64) return null;
  try {
    const key = createPrivateKey({ key: Buffer.from(b64, "base64"), format: "der", type: "pkcs8" });
    if (key.asymmetricKeyType !== "ed25519") throw new Error("not ed25519");
    return key;
  } catch {
    throw new Error("JAM_SIGNING_KEY is not a base64 PKCS#8 Ed25519 private key");
  }
}

export const signText = (key, text) => sign(null, Buffer.from(text), key).toString("base64");

export function verifyText(publicPem, text, signatureB64) {
  try {
    return verify(null, Buffer.from(text), createPublicKey(publicPem), Buffer.from(signatureB64, "base64"));
  } catch {
    return false;
  }
}

/** First 16 hex characters of SHA-256 over the public key's SPKI DER: names the key in published files. */
export function keyId(publicPem) {
  const der = createPublicKey(publicPem).export({ type: "spki", format: "der" });
  return createHash("sha256").update(der).digest("hex").slice(0, 16);
}

export const publicPemOf = (key) => createPublicKey(key).export({ type: "spki", format: "pem" });

/** { key_id, signature } over the epoch statement, or null without a key (the epoch still closes). */
export function signEpoch(key, { epoch, root }) {
  if (!key) return null;
  return { key_id: keyId(publicPemOf(key)), signature: signText(key, epochStatement({ epoch, root })) };
}

async function main([command, dir]) {
  if (command !== "new" || !dir) throw new Error("usage: node tools/signing.mjs new <dir>");
  const { privateB64, publicPem } = newKeyPair();
  await writeFile(join(dir, "jam-signing.key"), `${privateB64}\n`, { mode: 0o600, flag: "wx" });
  await writeFile(join(dir, "jam-signing.pub.pem"), publicPem, { flag: "wx" });
  process.stdout.write(`key id ${keyId(publicPem)}; private key in ${join(dir, "jam-signing.key")} (not printed)\n`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main(process.argv.slice(2)).catch((e) => {
    process.stderr.write(`signing: ${e.message}\n`);
    process.exitCode = 1;
  });
}
