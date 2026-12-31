// Decide whether a page needs a warning before it opens (whitepaper §9.2, §15.1). The bloom filter
// is checked on the device; only on a possible hit are 8-hex-character hash prefixes sent through the
// injected `lookup`, and the full hashes are compared here. The host itself never leaves the device.

import { bloomHas } from "./shared/bloom.js";
import { parseTarget, URL_TYPE } from "./shared/canonical.js";
import { prefixOf, sha256Hex } from "./shared/hash.js";
import { lookalikeBrand } from "./shared/lookalike.js";

const WARN_ORDER = ["SUSPICIOUS", "DANGEROUS", "CRITICAL"]; // least to most severe
const WARN_LABELS = new Set(WARN_ORDER);
const WEB = new Set(["http:", "https:"]);

/** Only entries on the official list: active and suspicious or worse (no pending or delisted ones).
 * SUSPICIOUS entries come from node-confirmed automatic checks and get a milder warning page. */
export const isWarning = (entry) => entry.status === "ACTIVE" && WARN_LABELS.has(entry.label);

const isJamSource = (source) => source.startsWith("jam-");

/** A SUSPICIOUS entry listed only by outside reports (e.g. unadjudicated 165 reports), not by Jam's own checks. */
export const isReportOnly = (entry) => {
  const sources = entry.sources ?? [];
  return sources.length > 0 && !sources.some(isJamSource);
};

/** Graded warnings: a site flagged only by Jam's automatic checks gets a banner, never the full-page block. */
export function actionFor(result) {
  if (result.verdict !== "warn") return "none";
  return result.match.label === "SUSPICIOUS" ? "banner" : "block";
}

const severity = (e) => WARN_ORDER.indexOf(e.label) * 1000 + (e.risk_score ?? 0);

/** The host and its parent domain may both be listed: the most severe entry decides block or banner. */
const mostSevere = (entries) => entries.reduce((a, e) => (!a || severity(e) > severity(a) ? e : a), null);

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

const LINE_HANDLE = /^@[a-z0-9._-]{2,}$/i;

/** Lookup keys for text pasted into the popup: a web address, a phone number or a LINE ID ("@id"), or null. */
export function pastedKeys(text) {
  const value = String(text ?? "").trim().replace(/^tel:/i, "");
  if (!value) return null;
  const parsed = parseTarget(LINE_HANDLE.test(value) ? `line:${value}` : value);
  return parsed.lookupKeys ?? null;
}

/** { verdict: "skip" | "safe" | "warn", match? } for the page at `url`. */
export const checkUrl = (url, deps) => checkKeys(pageKeys(url), deps);

/** The same check for pasted text; like pages, nothing leaves the device without a bloom hit.
 * A pasted web address also gets the look-alike name check, as when the page is opened. */
export async function checkPasted(text, deps) {
  const result = await checkKeys(pastedKeys(text), deps);
  const host = result.verdict === "safe" ? pastedHost(text) : null;
  const match = host && lookalikeMatch(`https://${host}/`, deps.brands);
  return match ? { verdict: "warn", match } : result;
}

function pastedHost(text) {
  const parsed = parseTarget(String(text ?? "").trim());
  return parsed.type === URL_TYPE ? parsed.host : null;
}

async function checkKeys(keys, { bloom, lookup }) {
  if (!keys) return { verdict: "skip" };
  const hits = await bloomHits(keys, bloom);
  if (!hits.length) return { verdict: "safe" };
  const entries = await lookup([...new Set(hits.map(prefixOf))]);
  const match = mostSevere(entries.filter((e) => hits.includes(e.key_hash) && isWarning(e)));
  return match ? { verdict: "warn", match } : { verdict: "safe" };
}

/** A web page not on the list whose name imitates a listed brand: suspicious on this device only. */
function lookalikeMatch(url, brands) {
  if (!brands || !pageKeys(url)) return null;
  const hit = lookalikeBrand(new URL(url).hostname, brands);
  return hit && { label: "SUSPICIOUS", status: "ACTIVE", sources: ["jam-local"], lookalike: hit.brand, brandName: hit.name };
}

/** checkUrl, then the look-alike name check for pages the list does not know. `brands` is a lookalike.js
 * index, or null when it failed to load. The name check sends nothing. */
export async function checkPage(url, deps) {
  const result = await checkUrl(url, deps);
  if (result.verdict !== "safe") return result;
  const match = lookalikeMatch(url, deps.brands);
  return match ? { verdict: "warn", match } : result;
}
