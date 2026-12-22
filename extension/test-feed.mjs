// A bloom signed by a throwaway Ed25519 key, for the end-to-end check and the store screenshots: the extension
// is built (or served) trusting that key, so nothing depends on Jam's real key or list.

import { createHash, createPrivateKey } from "node:crypto";
import { writeFile } from "node:fs/promises";
import { buildBloom, encodeBloom } from "../shared/bloom.js";
import { sha256Hex } from "../shared/hash.js";
import { bloomStatement, wrapFeed } from "../shared/signedfeed.js";
import { keyId, newKeyPair, publicPemOf, signText } from "../tools/signing.mjs";
import { pageKeys } from "./src/decide.js";

/** Same signing as tools/build-bloom.mjs signBloom, which needs the database module and is not open source. */
function signBloom(key, epoch, body) {
  const sha256 = createHash("sha256").update(body).digest("hex");
  const signature = new Uint8Array(Buffer.from(signText(key, bloomStatement({ epoch, sha256 })), "base64"));
  return wrapFeed({ epoch: String(epoch), keyId: keyId(publicPemOf(key)), signature, payload: body });
}

/** { pem (path of the public key written to `dir`), publicPem, hashes, bloom } for a bloom holding `urls`. */
export async function makeFeed(dir, urls) {
  const pair = newKeyPair();
  const key = createPrivateKey({ key: Buffer.from(pair.privateB64, "base64"), format: "der", type: "pkcs8" });
  await writeFile(`${dir}/key.pub.pem`, pair.publicPem);
  const hashes = await Promise.all(urls.flatMap((url) => pageKeys(url)).map(sha256Hex));
  return { pem: `${dir}/key.pub.pem`, publicPem: pair.publicPem, hashes, bloom: Buffer.from(signBloom(key, 1, encodeBloom(buildBloom(hashes)))) };
}
