// The bloom filter download: the same file for every user, refreshed at most once an hour with ETag
// (the list is rebuilt hourly; an unchanged list answers 304).
// Every file must carry Jam's signature (shared/signedfeed.js) and an epoch no older than the copy in hand,
// so a mirror or a tampered download cannot change or roll back the list. Mirrors are tried in order.
// Kept in the Cache API so a restarted service worker does not download it again. If a refresh fails,
// the last good copy keeps protecting; with no copy at all, pages open unchecked (fail open).

import { decodeBloom } from "./shared/bloom.js";
import { verifyFeed } from "./shared/signedfeed.js";

const CACHE = "jam-feed";
const REFRESH_MS = 60 * 60 * 1000;
let memory = null; // { url, at, bloom }

const fetchedAt = (res) => Number(res?.headers.get("x-fetched-at") ?? 0);
const bytesOf = async (res) => new Uint8Array(await res.clone().arrayBuffer());

async function stamp(cacheKey, bytes, etag, now) {
  const stamped = new Response(bytes, { headers: { etag: etag ?? "", "x-fetched-at": String(now) } });
  await (await caches.open(CACHE)).put(cacheKey, stamped.clone());
  return stamped;
}

/** Throws when the file is unsigned, forged or older than `minEpoch`. */
async function accept(bytes, key, minEpoch) {
  const { epoch } = await verifyFeed(bytes, key);
  if (minEpoch != null && BigInt(epoch) < BigInt(minEpoch)) throw new Error(`older epoch ${epoch} < ${minEpoch}`);
}

async function download(url, { key, cacheKey, previous, minEpoch }, now) {
  const etag = previous?.headers.get("etag");
  const res = await fetch(url, { credentials: "omit", cache: "no-store", headers: etag ? { "If-None-Match": etag } : {} });
  if (res.status === 304 && previous) return stamp(cacheKey, await bytesOf(previous), etag, now);
  if (!res.ok) throw new Error(`bloom download failed: ${res.status}`);
  const bytes = await bytesOf(res);
  await accept(bytes, key, minEpoch);
  return stamp(cacheKey, bytes, res.headers.get("etag"), now);
}

async function firstGood(urls, context, now) {
  const errors = [];
  for (const url of urls) {
    try {
      return await download(url, context, now);
    } catch (e) {
      errors.push(e.message);
    }
  }
  throw new Error(errors.join("; "));
}

/** The cached copy and its epoch, or nothing when it fails today's check (an unsigned file from an older
 * version, or another key after a rotation): such a copy must neither block the download nor earn a 304. */
async function cachedCopy(cacheKey, key) {
  const previous = await (await caches.open(CACHE)).match(cacheKey);
  if (!previous) return {};
  try {
    return { previous, minEpoch: (await verifyFeed(await bytesOf(previous), key)).epoch };
  } catch {
    return {};
  }
}

async function freshResponse({ urls, key }, now) {
  const cacheKey = urls[0];
  const { previous, minEpoch = null } = await cachedCopy(cacheKey, key);
  if (previous && now - fetchedAt(previous) < REFRESH_MS) return previous;
  try {
    return await firstGood(urls, { key, cacheKey, previous, minEpoch }, now);
  } catch (e) {
    if (previous) return previous;
    throw e;
  }
}

/** Decoded bloom filter from `{ urls, key }`, served from memory, the cache or the first good mirror. */
export async function loadBloom(source, now = Date.now()) {
  if (memory?.url === source.urls[0] && now - memory.at < REFRESH_MS) return memory.bloom;
  const { payload } = await verifyFeed(await bytesOf(await freshResponse(source, now)), source.key);
  memory = { url: source.urls[0], at: now, bloom: decodeBloom(payload) };
  return memory.bloom;
}
