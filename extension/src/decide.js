// Decide whether a page needs a warning before it opens (whitepaper §9.2, §15.1). The bloom filter
// is checked on the device; only on a possible hit are 8-hex-character hash prefixes sent through the
// injected `lookup`, and the full hashes are compared here. The host itself never leaves the device.

import { bloomHas } from "./shared/bloom.js";
import { parseTarget, URL_TYPE } from "./shared/canonical.js";
import { prefixOf, sha256Hex } from "./shared/hash.js";

const WARN_LABELS = new Set(["SUSPICIOUS", "DANGEROUS", "CRITICAL"]);
const WEB = new Set(["http:", "https:"]);

/** Only entries on the official list: active and suspicious or worse (no pending or delisted ones).
 * SUSPICIOUS entries come from node-confirmed automatic checks and get a milder warning page. */
export const isWarning = (entry) => entry.status === "ACTIVE" && WARN_LABELS.has(entry.label);

/** Graded warnings: a site flagged only by Jam's automatic checks gets a banner, never the full-page block. */
export function actionFor(result) {
  if (result.verdict !== "warn") return "none";
  return result.match.label === "SUSPICIOUS" ? "banner" : "block";
}

/** Lookup keys for an http(s) page, or null for anything else. */
export function pageKeys(url) {
  let protocol;
  try { protocol = new URL(url).protocol; } catch { return null; }
  if (!WEB.has(protocol)) return null;
  const parsed = parseTarget(url);
  return parsed.type === URL_TYPE ? parsed.lookupKeys : null;
}

async function bloomHits(keys, bloom) {
  const hashes = await Promise.all(keys.map(sha256Hex));
  return hashes.filter((h) => bloomHas(bloom, h));
}

/** { verdict: "skip" | "safe" | "warn", match? } for the page at `url`. */
export async function checkUrl(url, { bloom, lookup }) {
  const keys = pageKeys(url);
  if (!keys) return { verdict: "skip" };
  const hits = await bloomHits(keys, bloom);
  if (!hits.length) return { verdict: "safe" };
  const entries = await lookup([...new Set(hits.map(prefixOf))]);
  const match = entries.find((e) => hits.includes(e.key_hash) && isWarning(e));
  return match ? { verdict: "warn", match } : { verdict: "safe" };
}
