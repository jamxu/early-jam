// Calls to Jam's Edge Functions. No cookies or identifiers are sent; lookup carries hash prefixes only.
// build.mjs --api replaces API_BASE for local testing.

import { hostOf } from "./allow.js";
import { JAM_KEY } from "./key.js";
import { MESSAGING_ID, parseTarget } from "./shared/canonical.js";

export const API_BASE = "https://gotpajbondtyhqpparjb.supabase.co/functions/v1";
/** The same signed bloom on Cloudflare R2 (tools/mirror-bloom.mjs), for when the API is down or blocked. */
export const BLOOM_MIRROR_URL = "https://feed.jambrowser.com/bloom-v1";
/** Where the signed bloom comes from: the URLs are tried in order (mirrors go after the API). */
export const BLOOM_SOURCE = { urls: [`${API_BASE}/bloom`, BLOOM_MIRROR_URL], key: JAM_KEY };

const LOOKUP_TTL_MS = 5 * 60 * 1000; // same as the server's Cache-Control
const lookupCache = new Map();

async function readEnvelope(res) {
  const body = await res.json();
  if (!body.success) throw new Error(body.error || `http_${res.status}`);
  return body.data;
}

async function fetchLookup(prefixes) {
  const query = prefixes.map((p) => `p=${p}`).join("&");
  return (await readEnvelope(await fetch(`${API_BASE}/lookup?${query}`, { credentials: "omit" }))).matches;
}

/** Entries sharing any of the 8-hex prefixes, cached for five minutes in memory only. */
export async function lookup(prefixes, now = Date.now()) {
  const key = [...prefixes].sort().join(",");
  const hit = lookupCache.get(key);
  if (hit && now - hit.at < LOOKUP_TTL_MS) return hit.matches;
  const matches = await fetchLookup(prefixes);
  lookupCache.set(key, { at: now, matches });
  return matches;
}

/** The user sends the current site to Jam (button only, never automatic): its host name and nothing else,
 * so paths, queries and fragments, which can hold tokens or personal data, stay in the browser. Jam checks it
 * automatically and keeps it for human review. */
export async function submitSite(url) {
  const target = hostOf(url);
  if (!target) throw new Error("not_a_site");
  // An account page (facebook.com/someone, line.me/ti/p/…) would otherwise report the whole platform.
  if (parseTarget(url).type === MESSAGING_ID) throw new Error("platform_account");
  const res = await fetch(`${API_BASE}/analyze`, {
    method: "POST", credentials: "omit", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target }),
  });
  return readEnvelope(res);
}
