// Automatic analysis of a domain: name score, RDAP registration age, homepage text, links to
// listed targets and kit fingerprint. scorePage is the deterministic Stage 2 on a stored bundle.
// Shared by supabase/functions/analyze and verifier nodes; fetch and clock are injected so a node
// (tools/node.mjs) can re-run the check from its own network and tests can fake both.

import { nameScore } from "./nrdscore.js";
import { skeletonHash } from "./fingerprint.js";
import { linkedTargets, listedLinks, pageContacts } from "./linked.js";
import { apkLinks, pageType, phishingHit } from "./pagecheck.js";
import { fetchPublicText } from "./safefetch.js";
import { autoVerdict } from "./verdict.js";

const RDAP_TIMEOUT_MS = 5_000;
const DAY_MS = 86_400_000;
const MAX_CONTACTS = 20; // contact targets kept as evidence per page

// Phones, chat and social accounts, emails and wallets on the page: evidence for the result page, not scored.
const contactKeys = (page, host, popular) =>
  pageContacts(page, host, popular).slice(0, MAX_CONTACTS).map((t) => t.key);

async function domainAgeDays(domain, fetchImpl, now) {
  try {
    const res = await fetchImpl(`https://rdap.org/domain/${domain}`, { signal: AbortSignal.timeout(RDAP_TIMEOUT_MS) });
    if (!res.ok) return null;
    const events = (await res.json()).events ?? [];
    const reg = events.find((e) => e.eventAction === "registration")?.eventDate;
    return reg ? Math.floor((now - Date.parse(reg)) / DAY_MS) : null;
  } catch {
    return null;
  }
}

// LINE's in-app browser on an iPhone: most scam links in Taiwan arrive through LINE, and some
// sites show their real page only to phones.
export const MOBILE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
  + "(KHTML, like Gecko) Mobile/15E148 Safari Line/14.19.0";

export async function homepage(host, fetchImpl = fetch, userAgent = undefined) {
  const options = userAgent ? { fetchImpl, userAgent } : { fetchImpl };
  const first = await fetchPublicText(`https://${host}/`, options);
  return "error" in first ? fetchPublicText(`http://${host}/`, options) : first;
}

// Links are judged off-site against the domain reached after redirects, not the one asked for.
const finalHost = (url, host) => (URL.canParse(url) ? new URL(url).hostname : host);

/**
 * Stage 2 (whitepaper §5.3, §5.7): deterministic score of one evidence bundle. No network access;
 * the same bundle, age and list state always give the same result.
 * @param {string} domain registrable domain, scored by name
 * @param {string} host host whose homepage the bundle holds
 * @param {{ status: number, url: string, text: string } | null} bundle fetched homepage, or null
 * linked.lookup(keys) resolves to the subset of keys in the official list; linked.popular holds
 * registrable domains never used as evidence. Without `linked` the linked-target rule is off.
 * kit.lookup(skeletonHash, ownKey) resolves to strongly listed sites with the same fingerprint.
 * @param {{ model: { weights: object, threshold: number }, ageDays?: number|null, fetched?: number|string|null,
 *   linked?: { lookup: (keys: string[]) => Promise<Set<string>>, popular: Set<string> } | null,
 *   kit?: { lookup: (hash: string, ownKey: string) => Promise<string[]> } | null }} o
 */
export async function scorePage(domain, host, bundle,
  { model, ageDays = null, fetched = bundle?.status ?? null, linked = null, kit = null }) {
  const score = nameScore(domain, model.weights);
  const hit = bundle ? phishingHit(bundle.text, host) ?? pageType(bundle.text, finalHost(bundle.url, host)) : null;
  const linkedListed = bundle && linked ? await listedLinkKeys(bundle, host, linked) : [];
  const fingerprint = bundle ? await skeletonHash(bundle.text, bundle.status) : null;
  const kitMatches = fingerprint && kit ? await kit.lookup(fingerprint, `domain:${host}`) : [];
  const verdict = autoVerdict({ nameScore: score, threshold: model.threshold, ageDays, page: hit, linkedListed, kitMatches });
  return { verdict, evidence: { nameScore: score, ageDays, page: hit?.[0] ?? null, pageSignals: hit?.[1] ?? [], fetched,
    linkedListed, skeleton: fingerprint, kitMatches, apkLinks: bundle ? apkLinks(bundle.text, bundle.url) : [],
    finalUrl: bundle?.url ?? null, contacts: bundle ? contactKeys(bundle, host, linked?.popular ?? new Set()) : [] } };
}

/**
 * Fetch RDAP age and the homepage with the default and the mobile user agent, then score them
 * (scorePage) and keep the higher-scoring variant (the default one on a tie, unless only the mobile
 * one loaded). `page` is the kept homepage, left out of the evidence so the reporter can store it
 * as the evidence bundle; evidence.ua names the variant, evidence.uaDiffers notes that the two
 * variants fetched or classified differently (possible cloaking, recorded but not scored), and
 * evidence.redirects lists the kept page's redirect hops. evidence.scoredAt is the wall-clock time
 * just before the list lookups, so a node re-scores against that list state.
 * @param {string} domain registrable domain, scored by name and RDAP
 * @param {string} host host whose homepage is fetched
 */
export async function analyzeDomain(domain, host,
  { model, fetchImpl = fetch, now = Date.now(), withPage = true, linked = null, kit = null }) {
  const [ageDays, pages] = await Promise.all([domainAgeDays(domain, fetchImpl, now),
    withPage ? Promise.all([homepage(host, fetchImpl), homepage(host, fetchImpl, MOBILE_UA)]) : [null]]);
  const scoredAt = new Date().toISOString();
  const options = { model, ageDays, linked, kit };
  const [main, mobile] = await Promise.all([scoreFetched(domain, host, pages[0], options),
    pages.length > 1 && !samePage(pages[0], pages[1]) ? scoreFetched(domain, host, pages[1], options) : null]);
  const result = pages.length > 1 ? pickVariant([main, mobile ?? main]) : main;
  return { ...result, evidence: { ...result.evidence, scoredAt } };
}

// Most sites serve both user agents the same page: score it once, without repeating the list lookups.
const samePage = (a, b) => "text" in a && "text" in b && a.text === b.text && a.status === b.status;

async function scoreFetched(domain, host, page, options) {
  const body = page && "text" in page ? page : null;
  const fetched = page ? ("error" in page ? page.error : page.status) : null;
  return { ...await scorePage(domain, host, body, { ...options, fetched }), page: body };
}

function pickVariant([main, mobile]) {
  const score = (r) => r.verdict.score;
  const useMobile = score(mobile) > score(main) || (score(mobile) === score(main) && !main.page && !!mobile.page);
  const kept = useMobile ? mobile : main;
  const uaDiffers = main.evidence.page !== mobile.evidence.page || main.evidence.fetched !== mobile.evidence.fetched;
  return { ...kept, evidence: { ...kept.evidence, ua: useMobile ? "mobile" : "default", uaDiffers,
    redirects: kept.page?.redirects ?? [] } };
}

async function listedLinkKeys(page, host, { lookup, popular }) {
  const targets = linkedTargets(page, host, popular);
  if (!targets.length) return [];
  return listedLinks(targets, await lookup([...new Set(targets.flatMap((t) => t.lookupKeys))]));
}
