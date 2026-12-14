// Public records for the result page (docs/roadmap.md), fetched by the visitor's own browser only
// after they ask for it: RDAP (registration), DNS-over-HTTPS plus RIPEstat (addresses, network,
// country) and crt.sh (certificates). Each request has its own timeout and each part fails on its own,
// so a slow crt.sh never hides the rest; the network lookup waits for DNS, so that part can take up to
// two timeouts. Jam's server is never involved. fetch is injected for tests.

export const PUBLIC_TIMEOUT_MS = 8_000;
const DNS_TYPES = new Set([1, 28]); // A, AAAA

export const rdapUrl = (domain) => `https://rdap.org/domain/${encodeURIComponent(domain)}`;
const dohUrl = (host, type) => `https://cloudflare-dns.com/dns-query?name=${encodeURIComponent(host)}&type=${type}`;
const asnUrl = (ip) => `https://stat.ripe.net/data/prefix-overview/data.json?resource=${encodeURIComponent(ip)}`;
const geoUrl = (ip) => `https://stat.ripe.net/data/maxmind-geo-lite/data.json?resource=${encodeURIComponent(ip)}`;
const crtUrl = (host) => `https://crt.sh/?q=${encodeURIComponent(host)}&output=json&exclude=expired`;
/** urlscan.io page for a host: shown as a plain link, opened only if the visitor clicks it. */
export const urlscanUrl = (host) => `https://urlscan.io/domain/${encodeURIComponent(host)}`;

const eventDate = (json, action) => (json.events ?? []).find((e) => e.eventAction === action)?.eventDate ?? null;
const vcardName = (entity) => (entity?.vcardArray?.[1] ?? []).find((f) => f[0] === "fn")?.[3] ?? null;

/** Registration and expiry dates and the registrar's name from an RDAP domain answer. */
export function rdapSummary(json) {
  const registrar = (json.entities ?? []).find((e) => (e.roles ?? []).includes("registrar"));
  return { registered: eventDate(json, "registration"), expires: eventDate(json, "expiration"), registrar: vcardName(registrar) };
}

/** IPv4 and IPv6 addresses in a DoH JSON answer, CNAMEs skipped. */
export const dnsSummary = (json) => (json.Answer ?? []).filter((a) => DNS_TYPES.has(a.type)).map((a) => a.data);

/** First announcing network of an address (RIPEstat prefix-overview), or null. */
export function asnSummary(json) {
  const first = json.data?.asns?.[0];
  return first ? { asn: first.asn, holder: first.holder } : null;
}

/** Country code of an address (RIPEstat maxmind-geo-lite), or null. */
export const countryOf = (json) => json.data?.located_resources?.[0]?.locations?.[0]?.country ?? null;

const utc = (t) => (t && !/(Z|[+-]\d\d:?\d\d)$/.test(t) ? `${t}Z` : t ?? null);
const issuerOrg = (name) => /(?:^|,\s*)O=([^,]+)/.exec(name ?? "")?.[1] ?? name ?? null;

/** Unexpired certificates (crt.sh): how many, first and latest issuance, latest issuer. */
export function certSummary(rows) {
  const sorted = [...rows].sort((a, b) => String(a.not_before).localeCompare(String(b.not_before)));
  const last = sorted.at(-1);
  return { count: rows.length, firstIssued: utc(sorted[0]?.not_before), latestIssued: utc(last?.not_before),
    latestIssuer: last ? issuerOrg(last.issuer_name) : null };
}

const failure = (e) => (e?.name === "AbortError" ? "timeout" : e?.message?.match(/^(http_\d+|bad_response|timeout)$/) ? e.message : "network");

async function fetchJson(url, { fetchImpl, timeoutMs, headers }) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetchImpl(url, { headers, signal: ctrl.signal, referrerPolicy: "no-referrer", credentials: "omit" });
    if (!res.ok) throw new Error(`http_${res.status}`);
    return await res.json().catch(() => { throw new Error("bad_response"); });
  } finally {
    clearTimeout(timer);
  }
}

/** { ok: true, data } or { ok: false, error } — one part's failure never throws past it. */
const settle = (promise) => promise.then((data) => ({ ok: true, data }), (e) => ({ ok: false, error: failure(e) }));

// ASN and country settle separately: RIPEstat's geo lookup is often slow and must not hide the ASN.
async function network(ip, o) {
  const [asn, geo] = await Promise.all([settle(fetchJson(asnUrl(ip), o)), settle(fetchJson(geoUrl(ip), o))]);
  const summary = asn.ok ? asnSummary(asn.data) : null;
  return summary && { ...summary, country: geo.ok ? countryOf(geo.data) : null };
}

// A and AAAA are asked in parallel; the part fails only when both do, with the A query's reason.
async function addressesOf(host, o) {
  const query = (type) => settle(fetchJson(dohUrl(host, type), { ...o, headers: { accept: "application/dns-json" } }));
  const answers = await Promise.all(["A", "AAAA"].map(query));
  if (!answers.some((a) => a.ok)) throw new Error(answers[0].error);
  return answers.filter((a) => a.ok).flatMap((a) => dnsSummary(a.data));
}

async function dnsPart(host, o) {
  const addresses = await addressesOf(host, o);
  return { addresses, network: addresses.length ? await network(addresses[0], o) : null };
}

/**
 * Load every public record for a website target.
 * @param {string} host the target's host (DNS, certificates)
 * @param {string} domain its registrable domain (RDAP)
 */
export async function loadPublicData(host, domain, { fetchImpl = fetch, timeoutMs = PUBLIC_TIMEOUT_MS,
  now = () => new Date().toISOString() } = {}) {
  const o = { fetchImpl, timeoutMs };
  const [rdap, dns, certs] = await Promise.all([settle(fetchJson(rdapUrl(domain), o).then(rdapSummary)),
    settle(dnsPart(host, o)), settle(fetchJson(crtUrl(host), o).then(certSummary))]);
  return { rdap, dns, certs, retrievedAt: now() };
}
