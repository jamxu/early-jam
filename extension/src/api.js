// Calls to Jam's Edge Functions. No cookies or identifiers are sent; lookup carries hash prefixes only.
// build.mjs --api replaces API_BASE for local testing.

export const API_BASE = "https://gotpajbondtyhqpparjb.supabase.co/functions/v1";
export const BLOOM_URL = `${API_BASE}/bloom`;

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

/** Automatic analysis. Sends the full address, so it runs only when the user presses the button. */
export async function analyze(target) {
  const res = await fetch(`${API_BASE}/analyze`, {
    method: "POST", credentials: "omit", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target }),
  });
  return readEnvelope(res);
}
