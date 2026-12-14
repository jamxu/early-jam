// SHA-256 helpers on Web Crypto (browser, Deno and Node 20+), plus hex conversion.

const encoder = new TextEncoder();

export function toHex(bytes) {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function fromHex(hex) {
  if (!/^([0-9a-f]{2})*$/i.test(hex)) throw new Error("invalid hex");
  return Uint8Array.from(hex.match(/../g) || [], (h) => parseInt(h, 16));
}

/** Hex SHA-256 of a UTF-8 string. */
export async function sha256Hex(text) {
  const digest = await globalThis.crypto.subtle.digest("SHA-256", encoder.encode(text));
  return toHex(new Uint8Array(digest));
}

/** Lookup prefix: the first 4 bytes (8 hex characters) of the key hash (whitepaper §9.2). */
export const PREFIX_HEX_LENGTH = 8;
export const prefixOf = (hashHex) => hashHex.slice(0, PREFIX_HEX_LENGTH);
