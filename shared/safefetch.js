// Fetch a user-supplied URL without reaching private networks (SSRF guard).
// Only http(s) on default ports, public host names, no credentials, size and time limits,
// and every redirect hop re-validated. The fetch implementation is injected for testing.
// Residual risk: a public name that resolves to a private address (DNS rebinding) is not
// caught here, because Edge runtimes do not expose the resolved IP before connecting.

const BLOCKED_SUFFIXES = [".localhost", ".local", ".internal", ".lan", ".home", ".corp", ".intranet"];
// Public wildcard-DNS services that resolve names like 127.0.0.1.nip.io to the embedded IP.
const WILDCARD_DNS = ["nip.io", "sslip.io", "xip.io", "localtest.me", "lvh.me", "traefik.me"];
const DEFAULT_UA = "JamBrowser-analyzer/1.0";
export const LIMITS = { maxBytes: 1_000_000, timeoutMs: 8_000, maxRedirects: 3 };

/** Returns a URL object if the address is safe to fetch, otherwise null. */
export function safeUrl(raw) {
  let url;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  const host = url.hostname.toLowerCase().replace(/\.+$/, ""); // "localhost." is localhost
  if (!/^https?:$/.test(url.protocol) || url.username || url.password || url.port) return null;
  if (!host.includes(".") || host.startsWith("[") || /^[\d.]+$/.test(host)) return null;
  if (host === "localhost" || BLOCKED_SUFFIXES.some((s) => host.endsWith(s))) return null;
  if (WILDCARD_DNS.some((d) => host === d || host.endsWith(`.${d}`))) return null;
  return url;
}

const failure = (e) => ({ error: e?.name === "TimeoutError" ? "timeout" : "unreachable" });

async function readLimited(response, maxBytes) {
  const reader = response.body?.getReader();
  if (!reader) return new Uint8Array();
  const chunks = [];
  let size = 0;
  while (size < maxBytes) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    size += value.length;
  }
  await reader.cancel().catch(() => {});
  const out = new Uint8Array(Math.min(size, maxBytes));
  let offset = 0;
  for (const c of chunks) {
    const take = Math.min(c.length, out.length - offset);
    out.set(c.subarray(0, take), offset);
    offset += take;
  }
  return out;
}

function decode(bytes, contentType) {
  const charset = /charset=([\w-]+)/i.exec(contentType || "")?.[1];
  try {
    return new TextDecoder(charset || "utf-8").decode(bytes);
  } catch {
    return new TextDecoder("utf-8").decode(bytes);
  }
}

/**
 * Fetch raw bytes from a public URL. Returns { status, url, bytes, contentType, redirects } or { error };
 * redirects lists every URL that answered with a redirect, in order.
 * @param {string} raw
 * @param {{ fetchImpl?: typeof fetch, limits?: typeof LIMITS, userAgent?: string, accept?: string }} [options]
 */
export async function fetchPublicBytes(raw, { fetchImpl = fetch, limits = LIMITS, userAgent = DEFAULT_UA,
  accept = "*/*" } = {}) {
  let url = safeUrl(raw);
  const redirects = [];
  for (let hop = 0; url && hop <= limits.maxRedirects; hop++) {
    let response;
    try {
      response = await fetchImpl(url, {
        redirect: "manual",
        signal: AbortSignal.timeout(limits.timeoutMs),
        headers: { "User-Agent": userAgent, Accept: accept },
      });
    } catch (e) {
      return failure(e);
    }
    if (response.status >= 300 && response.status < 400) {
      redirects.push(url.href);
      try {
        url = safeUrl(new URL(response.headers.get("location") || "", url).href);
      } catch {
        url = null; // malformed Location
      }
      continue;
    }
    try {
      return { status: response.status, url: url.href, bytes: await readLimited(response, limits.maxBytes),
        contentType: response.headers.get("content-type"), redirects };
    } catch (e) {
      return failure(e); // a body cut off midway is an error: tools read a missing contact as removed from the page
    }
  }
  return { error: url ? "too_many_redirects" : "blocked_address" };
}

/**
 * Fetch HTML text from a public URL. Returns { status, url, text, redirects } or { error }.
 * @param {string} raw
 * @param {{ fetchImpl?: typeof fetch, limits?: typeof LIMITS, userAgent?: string }} [options]
 */
export async function fetchPublicText(raw, options = {}) {
  const r = await fetchPublicBytes(raw, { ...options, accept: "text/html" });
  if ("error" in r) return r;
  return { status: r.status, url: r.url, text: decode(r.bytes, r.contentType), redirects: r.redirects };
}
