// Difference hash (dHash) of a site icon, compared with the official icons of brands.json
// (docs/risk-backend.md "品牌圖示比對"). The caller scales the icon to 9 x 8 pixels; each of the
// 64 bits says whether a pixel is darker than its right-hand neighbour, so re-encoding, resizing
// and uniform brightness changes keep the hash, while a different picture changes many bits.

import { officialFor } from "./pagecheck.js";

const WIDTH = 9;
const HEIGHT = 8;
// Bits two icons may differ by and still count as the same picture (out of 64), set from the
// popular-site measurement in tools/rule-fp.mjs: at 4, imdb.com matched BBC (2026-12-02).
export const MAX_ICON_DISTANCE = 3;
// A blank, flat or undecodable icon hashes to (nearly) all zeros and would match every other flat one.
const MIN_BITS = 4;

/** Rec. 601 luma of each pixel of RGBA bytes (alpha already composited by the caller). */
export function grayFromRgba(rgba) {
  const gray = [];
  for (let i = 0; i < rgba.length; i += 4) gray.push(0.299 * rgba[i] + 0.587 * rgba[i + 1] + 0.114 * rgba[i + 2]);
  return gray;
}

/** 16 hex digits: row by row, bit set when a pixel is darker than the next one to its right. */
export function dhash(gray) {
  if (gray.length !== WIDTH * HEIGHT) throw new Error(`dhash needs ${WIDTH * HEIGHT} pixels, got ${gray.length}`);
  let bits = 0n;
  for (let y = 0; y < HEIGHT; y += 1) {
    for (let x = 0; x < WIDTH - 1; x += 1) bits = (bits << 1n) | (gray[y * WIDTH + x] < gray[y * WIDTH + x + 1] ? 1n : 0n);
  }
  return bits.toString(16).padStart(16, "0");
}

/** Number of differing bits between two hex hashes. */
export function hamming(a, b) {
  let diff = BigInt(`0x${a}`) ^ BigInt(`0x${b}`);
  let count = 0;
  for (; diff; diff &= diff - 1n) count += 1;
  return count;
}

/** { key, distance } of the reference icon closest to hash, or null when there are none. */
export function nearestIcon(hash, icons) {
  return Object.entries(icons).map(([key, ref]) => ({ key, distance: hamming(hash, ref) }))
    .reduce((best, c) => (!best || c.distance < best.distance ? c : best), null);
}

/** True when the hash has enough set bits to stand for a picture rather than a flat square. */
export const informative = (hash) => hamming(hash, "0") >= MIN_BITS;

/** Brand whose official icon this one matches, when the host is not that brand's own; else null. */
export function iconLookalike(hash, host, icons, max = MAX_ICON_DISTANCE) {
  const near = informative(hash) ? nearestIcon(hash, icons) : null;
  return near && near.distance <= max && !officialFor(host.toLowerCase(), near.key) ? near.key : null;
}
