// Bloom filter over SHA-256 key hashes (whitepaper §9.2 step 1). The browser checks it locally and
// asks the server, with a hash prefix only, just for possible hits; most pages never leave the device.
// Keys are already uniform hashes, so the k bit positions come from double hashing two 32-bit words.
// File format: "JAMB" | version u8 | k u8 | m (bits) u32 big-endian | bit array.

const MAGIC = "JAMB";
const VERSION = 1;
const HEADER_BYTES = 10;

/** Bits (multiple of 8) and hash count for `count` keys at the given false-positive rate. */
export function bloomSize(count, fpRate) {
  const n = Math.max(count, 1);
  const bits = Math.ceil((-n * Math.log(fpRate)) / Math.LN2 ** 2);
  return { m: Math.ceil(bits / 8) * 8, k: Math.max(1, Math.round((bits / n) * Math.LN2)) };
}

function positions(hashHex, m, k) {
  const h1 = parseInt(hashHex.slice(0, 8), 16);
  const h2 = (parseInt(hashHex.slice(8, 16), 16) | 1) >>> 0; // odd and unsigned
  return Array.from({ length: k }, (_, i) => (h1 + i * h2) % m);
}

/** Filter holding every hex key hash in `hashes`. */
export function buildBloom(hashes, fpRate = 0.01) {
  const { m, k } = bloomSize(hashes.length, fpRate);
  const bits = new Uint8Array(m / 8);
  for (const hash of hashes) {
    for (const p of positions(hash, m, k)) bits[p >> 3] |= 1 << (p & 7);
  }
  return { m, k, bits };
}

/** True when the key hash may be in the set; false means it is certainly not. */
export function bloomHas({ m, k, bits }, hashHex) {
  return positions(hashHex, m, k).every((p) => (bits[p >> 3] >> (p & 7)) & 1);
}

export function encodeBloom({ m, k, bits }) {
  const out = new Uint8Array(HEADER_BYTES + bits.length);
  out.set(new TextEncoder().encode(MAGIC), 0);
  const view = new DataView(out.buffer);
  view.setUint8(4, VERSION);
  view.setUint8(5, k);
  view.setUint32(6, m);
  out.set(bits, HEADER_BYTES);
  return out;
}

export function decodeBloom(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const magic = new TextDecoder().decode(bytes.subarray(0, 4));
  if (bytes.length < HEADER_BYTES || magic !== MAGIC || view.getUint8(4) !== VERSION) {
    throw new Error("not a Jam bloom file");
  }
  const k = view.getUint8(5);
  const m = view.getUint32(6);
  if (bytes.length !== HEADER_BYTES + m / 8) throw new Error("truncated bloom file");
  return { m, k, bits: bytes.slice(HEADER_BYTES) };
}
