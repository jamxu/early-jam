// External timestamps for a 32-byte digest (roadmap batch F), without writing to any chain:
// - OpenTimestamps: public calendars aggregate many digests into one Bitcoin transaction; the
//   .ots file is pending at first and anyone can later run `ots upgrade` / `ots verify` on it.
// - RFC 3161: a time-stamping authority signs the digest and the time at once; check it with
//   `openssl ts -verify -digest <hex> -in file.tsr -CAfile <TSA chain>`.
// Both return null when no service answered, so a failed service never stops the daily run.

import { randomBytes } from "node:crypto";

const ascii = (s) => [...new TextEncoder().encode(s)];
export const OTS_MAGIC = Uint8Array.from([0x00, ...ascii("OpenTimestamps"), 0x00, 0x00, ...ascii("Proof"), 0x00,
  0xbf, 0x89, 0xe2, 0xe8, 0x84, 0xe8, 0x92, 0x94]);
const OTS_VERSION = 0x01;
const OP_SHA256 = 0x08;
const FORK = 0xff;
const TIMEOUT_MS = 20_000;

export const OTS_CALENDARS = ["https://a.pool.opentimestamps.org", "https://b.pool.opentimestamps.org",
  "https://a.pool.eternitywall.com"];
export const TSA_URLS = ["http://timestamp.digicert.com", "https://freetsa.org/tsr"];

const concat = (...parts) => Uint8Array.from(parts.flatMap((p) => [...p]));

/** .ots file for a SHA-256 digest from the calendars' answers (each a serialized timestamp). */
export function otsFile(digest, answers) {
  const branches = answers.flatMap((a, i) => (i < answers.length - 1 ? [Uint8Array.of(FORK), a] : [a]));
  return concat(OTS_MAGIC, [OTS_VERSION, OP_SHA256], digest, ...branches);
}

/** The digest an .ots file stamps, or null when it is not a SHA-256 OpenTimestamps proof. */
export function otsDigest(file) {
  const head = OTS_MAGIC.length;
  if (file.length < head + 34 || OTS_MAGIC.some((b, i) => file[i] !== b)) return null;
  if (file[head] !== OTS_VERSION || file[head + 1] !== OP_SHA256) return null;
  return file.subarray(head + 2, head + 34);
}

async function post(fetch, url, body, headers) {
  try {
    const res = await fetch(url, { method: "POST", body, headers, signal: AbortSignal.timeout(TIMEOUT_MS) });
    return res.ok ? new Uint8Array(await res.arrayBuffer()) : null;
  } catch {
    return null;
  }
}

export async function stampOts(digest, { fetch = globalThis.fetch, calendars = OTS_CALENDARS } = {}) {
  const headers = { accept: "application/vnd.opentimestamps.v1", "content-type": "application/x-www-form-urlencoded" };
  const answers = await Promise.all(calendars.map((c) => post(fetch, `${c}/digest`, digest, headers)));
  const ok = answers.filter((a) => a && a.length);
  return ok.length ? otsFile(digest, ok) : null;
}

// --- RFC 3161 (only the DER this request and check need) ---

function der(tag, body) {
  const len = body.length;
  const head = len < 0x80 ? [len] : len < 0x100 ? [0x81, len] : [0x82, len >> 8, len & 0xff];
  return concat([tag], head, body);
}

const SHA256_ALG = Uint8Array.from([0x30, 0x0d, 0x06, 0x09, 0x60, 0x86, 0x48, 0x01, 0x65, 0x03, 0x04, 0x02, 0x01, 0x05, 0x00]);
const positive = (bytes) => (bytes[0] & 0x80 ? concat([0x00], bytes) : bytes);

// A first byte of zero followed by one below 0x80 would be a non-minimal DER INTEGER that strict TSAs reject.
function randomNonce() {
  const n = randomBytes(8);
  n[0] = n[0] || 1;
  return n;
}

/** TimeStampReq: version 1, SHA-256 message imprint, nonce, certReq TRUE. */
export function tsQuery(digest, nonce = randomNonce()) {
  const imprint = der(0x30, concat(SHA256_ALG, der(0x04, digest)));
  return der(0x30, concat([0x02, 0x01, 0x01], imprint, der(0x02, positive(nonce)), [0x01, 0x01, 0xff]));
}

function readHeader(bytes, at) {
  const first = bytes[at + 1];
  if (first === undefined) return null;
  if (first < 0x80) return { tag: bytes[at], start: at + 2, length: first };
  const n = first & 0x7f;
  if (n < 1 || n > 3 || at + 2 + n > bytes.length) return null;
  let length = 0;
  for (let i = 0; i < n; i++) length = (length << 8) | bytes[at + 2 + i];
  return { tag: bytes[at], start: at + 2 + n, length };
}

/** PKIStatus of a TimeStampResp (0 granted, 1 granted with mods, 2+ refused), or null for bad bytes. */
export function tsrStatus(bytes) {
  const outer = readHeader(bytes, 0);
  const info = outer && outer.tag === 0x30 ? readHeader(bytes, outer.start) : null;
  const status = info && info.tag === 0x30 ? readHeader(bytes, info.start) : null;
  if (!status || status.tag !== 0x02 || status.length !== 1) return null;
  return bytes[status.start];
}

/** The token carries the digest as an OCTET STRING (its message imprint). */
export function tsrHasDigest(bytes, digest) {
  const needle = Buffer.from(concat([0x04, digest.length], digest));
  return Buffer.from(bytes).indexOf(needle) >= 0;
}

const granted = (bytes, digest) => Boolean(bytes) && [0, 1].includes(tsrStatus(bytes)) && tsrHasDigest(bytes, digest);

export async function stampTsa(digest, { fetch = globalThis.fetch, urls = TSA_URLS } = {}) {
  for (const url of urls) {
    const bytes = await post(fetch, url, tsQuery(digest), { "content-type": "application/timestamp-query" });
    if (granted(bytes, digest)) return bytes;
  }
  return null;
}
