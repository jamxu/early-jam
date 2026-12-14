// The bloom filter download: the same file for every user, refreshed at most once an hour with ETag
// (the list is rebuilt hourly; an unchanged list answers 304).
// Kept in the Cache API so a restarted service worker does not download it again. If a refresh fails,
// the last good copy keeps protecting; with no copy at all, pages open unchecked (fail open).

import { decodeBloom } from "./shared/bloom.js";

const CACHE = "jam-feed";
const REFRESH_MS = 60 * 60 * 1000;
let memory = null; // { url, at, bloom }

const fetchedAt = (res) => Number(res?.headers.get("x-fetched-at") ?? 0);

async function stamp(url, res, now) {
  const body = await res.arrayBuffer();
  const stamped = new Response(body, { headers: { etag: res.headers.get("etag") ?? "", "x-fetched-at": String(now) } });
  await (await caches.open(CACHE)).put(url, stamped.clone());
  return stamped;
}

async function refresh(url, previous, now) {
  const etag = previous?.headers.get("etag");
  const res = await fetch(url, { credentials: "omit", cache: "no-store", headers: etag ? { "If-None-Match": etag } : {} });
  if (res.status === 304 && previous) return stamp(url, previous, now);
  if (!res.ok) throw new Error(`bloom download failed: ${res.status}`);
  return stamp(url, res, now);
}

async function freshResponse(url, now) {
  const previous = await (await caches.open(CACHE)).match(url);
  if (previous && now - fetchedAt(previous) < REFRESH_MS) return previous;
  try {
    return await refresh(url, previous, now);
  } catch (e) {
    if (previous) return previous;
    throw e;
  }
}

/** Decoded bloom filter, from memory, the cache or the network. */
export async function loadBloom(url, now = Date.now()) {
  if (memory?.url === url && now - memory.at < REFRESH_MS) return memory.bloom;
  const res = await freshResponse(url, now);
  memory = { url, at: now, bloom: decodeBloom(new Uint8Array(await res.clone().arrayBuffer())) };
  return memory.bloom;
}
