import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { asnSummary, certSummary, countryOf, dnsSummary, loadPublicData, rdapSummary, urlscanUrl } from "../shared/publicdata.js";

const RDAP = {
  events: [{ eventAction: "registration", eventDate: "2026-11-20T04:00:00Z" },
    { eventAction: "expiration", eventDate: "2027-11-20T04:00:00Z" }],
  entities: [{ roles: ["registrar"], vcardArray: ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "Example Registrar, Inc."]]] }],
};
const DOH = { Status: 0, Answer: [{ type: 5, data: "cdn.example.net." }, { type: 1, data: "104.20.23.154" }, { type: 1, data: "172.66.147.243" }] };
const DOH6 = { Status: 0, Answer: [{ type: 28, data: "2606:4700::6810:179a" }] };
const ASN = { data: { asns: [{ asn: 13335, holder: "CLOUDFLARENET - Cloudflare, Inc." }] } };
const GEO = { data: { located_resources: [{ locations: [{ country: "US" }] }] } };
const CRT = [
  { issuer_name: "C=US, O=Let's Encrypt, CN=R11", not_before: "2026-11-21T00:00:00", not_after: "2027-02-19T00:00:00" },
  { issuer_name: "C=US, O=Google Trust Services, CN=WE1", not_before: "2026-11-25T00:00:00", not_after: "2027-02-23T00:00:00" },
];

describe("parsers", () => {
  test("RDAP: registration, expiry and registrar name", () => {
    assert.deepEqual(rdapSummary(RDAP), { registered: "2026-11-20T04:00:00Z", expires: "2027-11-20T04:00:00Z", registrar: "Example Registrar, Inc." });
  });

  test("RDAP without events or registrar gives nulls", () => {
    assert.deepEqual(rdapSummary({}), { registered: null, expires: null, registrar: null });
  });

  test("DoH: A and AAAA addresses only, CNAMEs skipped", () => {
    assert.deepEqual(dnsSummary(DOH), ["104.20.23.154", "172.66.147.243"]);
    assert.deepEqual(dnsSummary({ Status: 3 }), []);
  });

  test("RIPEstat: first ASN and country", () => {
    assert.deepEqual(asnSummary(ASN), { asn: 13335, holder: "CLOUDFLARENET - Cloudflare, Inc." });
    assert.equal(asnSummary({ data: { asns: [] } }), null);
    assert.equal(countryOf(GEO), "US");
    assert.equal(countryOf({ data: { located_resources: [] } }), null);
  });

  test("crt.sh: count, earliest and latest issuance, latest issuer", () => {
    assert.deepEqual(certSummary(CRT), { count: 2, firstIssued: "2026-11-21T00:00:00Z", latestIssued: "2026-11-25T00:00:00Z",
      latestIssuer: "Google Trust Services" });
    assert.deepEqual(certSummary([]), { count: 0, firstIssued: null, latestIssued: null, latestIssuer: null });
  });

  test("urlscan link names the host, encoded", () => {
    assert.equal(urlscanUrl("scam-shop.top"), "https://urlscan.io/domain/scam-shop.top");
  });
});

const ok = (body) => Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));
const hang = (init) => new Promise((_, reject) => init.signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))));

function fakeFetch(overrides = {}) {
  return (url, init = {}) => {
    const u = String(url);
    const service = u.includes("rdap") ? "rdap" : u.includes("type=AAAA") ? "dns6" : u.includes("dns-query") ? "dns" : u.includes("prefix-overview") ? "asn"
      : u.includes("geo-lite") ? "geo" : "crt";
    if (overrides[service]) return overrides[service](init);
    return ok({ rdap: RDAP, dns: DOH, dns6: DOH6, asn: ASN, geo: GEO, crt: CRT }[service]);
  };
}

describe("loadPublicData", () => {
  test("all services answer", async () => {
    const r = await loadPublicData("shop.scam-shop.top", "scam-shop.top", { fetchImpl: fakeFetch(), now: () => "2026-11-27T06:00:00Z" });
    assert.equal(r.rdap.ok, true);
    assert.equal(r.rdap.data.registrar, "Example Registrar, Inc.");
    assert.deepEqual(r.dns.data.addresses, ["104.20.23.154", "172.66.147.243", "2606:4700::6810:179a"]);
    assert.deepEqual(r.dns.data.network, { asn: 13335, holder: "CLOUDFLARENET - Cloudflare, Inc.", country: "US" });
    assert.equal(r.certs.data.count, 2);
    assert.equal(r.retrievedAt, "2026-11-27T06:00:00Z");
  });

  test("a hanging crt.sh times out alone; the rest still shows", async () => {
    const r = await loadPublicData("x.top", "x.top", { fetchImpl: fakeFetch({ crt: hang }), timeoutMs: 30 });
    assert.deepEqual(r.certs, { ok: false, error: "timeout" });
    assert.equal(r.rdap.ok, true);
    assert.equal(r.dns.ok, true);
  });

  test("an RDAP error status and a DoH network failure stay in their own parts", async () => {
    const r = await loadPublicData("x.top", "x.top", { fetchImpl: fakeFetch({
      rdap: () => Promise.resolve(new Response("not found", { status: 404 })),
      dns: () => Promise.reject(new TypeError("Failed to fetch")),
      dns6: () => Promise.reject(new TypeError("Failed to fetch")),
    }) });
    assert.deepEqual(r.rdap, { ok: false, error: "http_404" });
    assert.deepEqual(r.dns, { ok: false, error: "network" });
    assert.equal(r.certs.ok, true);
  });

  test("an IPv6-only host still shows its address and network", async () => {
    const r = await loadPublicData("x.top", "x.top", { fetchImpl: fakeFetch({ dns: () => ok({ Status: 0 }) }) });
    assert.deepEqual(r.dns.data.addresses, ["2606:4700::6810:179a"]);
    assert.equal(r.dns.data.network.asn, 13335);
  });

  test("a failed AAAA query keeps the IPv4 addresses", async () => {
    const r = await loadPublicData("x.top", "x.top", { fetchImpl: fakeFetch({ dns6: hang }), timeoutMs: 30 });
    assert.deepEqual(r.dns.data.addresses, ["104.20.23.154", "172.66.147.243"]);
  });

  test("both DNS queries timing out reports a timeout", async () => {
    const r = await loadPublicData("x.top", "x.top", { fetchImpl: fakeFetch({ dns: hang, dns6: hang }), timeoutMs: 30 });
    assert.deepEqual(r.dns, { ok: false, error: "timeout" });
  });

  test("a failed ASN lookup keeps the addresses", async () => {
    const r = await loadPublicData("x.top", "x.top", { fetchImpl: fakeFetch({ asn: () => Promise.reject(new TypeError("x")) }) });
    assert.equal(r.dns.ok, true);
    assert.deepEqual(r.dns.data.addresses, ["104.20.23.154", "172.66.147.243", "2606:4700::6810:179a"]);
    assert.equal(r.dns.data.network, null);
  });

  test("a slow country lookup keeps the network, country left empty", async () => {
    const r = await loadPublicData("x.top", "x.top", { fetchImpl: fakeFetch({ geo: hang }), timeoutMs: 30 });
    assert.deepEqual(r.dns.data.network, { asn: 13335, holder: "CLOUDFLARENET - Cloudflare, Inc.", country: null });
  });

  test("invalid JSON counts as a failure of that part only", async () => {
    const r = await loadPublicData("x.top", "x.top", { fetchImpl: fakeFetch({ crt: () => Promise.resolve(new Response("<html>", { status: 200 })) }) });
    assert.deepEqual(r.certs, { ok: false, error: "bad_response" });
    assert.equal(r.rdap.ok, true);
  });
});
