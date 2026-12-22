// Signed feed envelope (roadmap batch G): Jam's Ed25519 publishing key signs every bloom filter, so a
// mirror or a tampered download cannot change what the extension warns about. The signature travels
// inside the file, so any static mirror can serve it as is.
// File format: "JAMS" | version u8 | epoch u64 big-endian | key id 8 bytes | Ed25519 signature 64 bytes | payload.
// The signed text is bloomStatement(): "jam-bloom/1|<epoch>|<sha256 hex of payload>", in the style of the
// epoch and flag statements (tools/commitment.mjs), so anyone can check a file with the public key alone.
// Uses only WebCrypto, so the same code runs in the extension and in Node.

const MAGIC = "JAMS";
const VERSION = 1;
const KEY_ID_BYTES = 8;
const SIGNATURE_BYTES = 64;
const HEADER_BYTES = 4 + 1 + 8 + KEY_ID_BYTES + SIGNATURE_BYTES;

const toHex = (bytes) => Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
const fromHex = (hex) => Uint8Array.from(hex.match(/../g), (h) => parseInt(h, 16));
const fromBase64 = (b64) => Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));

export const bloomStatement = ({ epoch, sha256 }) => `jam-bloom/1|${epoch}|${sha256}`;

export async function payloadDigest(payload) {
  return toHex(new Uint8Array(await crypto.subtle.digest("SHA-256", payload)));
}

/** The file bytes for an already computed signature (64 raw bytes) over bloomStatement(). */
export function wrapFeed({ epoch, keyId, signature, payload }) {
  const out = new Uint8Array(HEADER_BYTES + payload.length);
  const view = new DataView(out.buffer);
  out.set(new TextEncoder().encode(MAGIC), 0);
  view.setUint8(4, VERSION);
  view.setBigUint64(5, BigInt(epoch));
  out.set(fromHex(keyId), 13);
  out.set(signature, 13 + KEY_ID_BYTES);
  out.set(payload, HEADER_BYTES);
  return out;
}

const isSignedFeed = (bytes) => bytes.length > HEADER_BYTES
  && new TextDecoder().decode(bytes.subarray(0, 4)) === MAGIC && bytes[4] === VERSION;

/** The envelope's fields, unverified. */
export function readFeed(bytes) {
  if (!isSignedFeed(bytes)) throw new Error("not a signed Jam feed");
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  return {
    epoch: view.getBigUint64(5).toString(),
    keyId: toHex(bytes.subarray(13, 13 + KEY_ID_BYTES)),
    signature: bytes.slice(13 + KEY_ID_BYTES, HEADER_BYTES),
    payload: bytes.slice(HEADER_BYTES),
  };
}

async function signatureHolds(trusted, { epoch, signature, payload }) {
  const key = await crypto.subtle.importKey("spki", fromBase64(trusted.spki), { name: "Ed25519" }, false, ["verify"]);
  const statement = new TextEncoder().encode(bloomStatement({ epoch, sha256: await payloadDigest(payload) }));
  return crypto.subtle.verify({ name: "Ed25519" }, key, signature, statement);
}

/** { epoch, payload } when `trusted` ({ id, spki base64 }) signed the file; throws otherwise. */
export async function verifyFeed(bytes, trusted) {
  const feed = readFeed(bytes);
  if (feed.keyId !== trusted.id) throw new Error(`unknown key ${feed.keyId}`);
  if (!(await signatureHolds(trusted, feed))) throw new Error("bad signature");
  return { epoch: feed.epoch, payload: feed.payload };
}
