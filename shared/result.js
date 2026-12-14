// Result page data (docs/roadmap.md): turns one lookup match (lookup?detail=1) into the parts the
// page shows under "Jam's own verification". Pure functions, no I/O: the page fetches, this shapes.

import { AUTO_CAP } from "./verdict.js";
import { isStrongListing } from "./listing.js";
import { CATEGORY_TEXT, REASON_TEXT, SOURCE_NAMES } from "./text.js";

export const APPEAL_EMAIL = "appeal@jambrowser.com";
// Jam's own listings made without a person: node consensus, or shown on a listed risky site.
// (jam-linked-crypto is named, not imported: early-jam's wallet.js stub does not export it.)
const AUTO_SOURCES = new Set(["jam-auto", "jam-linked", "jam-linked-crypto"]);
const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;

const reasonText = (id) => (Object.hasOwn(REASON_TEXT, id) ? REASON_TEXT[id] : id);
const sourceName = (id) => (Object.hasOwn(SOURCE_NAMES, id) ? SOURCE_NAMES[id] : id);
const categoryText = (c) => (c && Object.hasOwn(CATEGORY_TEXT, c) ? CATEGORY_TEXT[c] : c ?? null);
const automaticOnly = (sources) => sources.length > 0 && sources.every((s) => AUTO_SOURCES.has(s));

const basisOf = (ids, match) => (ids.length ? "rules" : match.linked_from?.length ? "linked" : "lists");

/**
 * Score, label and why: rule reasons for automatic or reviewed entries, the risky sites it was seen
 * on for a contact listed that way, otherwise the lists decide.
 */
export function verdictView(match) {
  const ids = match.review?.reasons ?? [];
  return {
    score: match.risk_score, label: match.label, category: categoryText(match.category), cap: AUTO_CAP,
    basis: basisOf(ids, match), reasons: ids.map((id) => ({ id, text: reasonText(id) })),
    automaticOnly: automaticOnly(match.sources),
  };
}

const sinceOf = (d) => d.listed_at ?? d.first_seen ?? null;
const sourceItem = (d) => ({ id: d.source, name: sourceName(d.source), category: categoryText(d.category),
  since: sinceOf(d), strong: isStrongListing([d.source]) });
const details = (match) => match.sources_detail ?? match.sources.map((source) => ({ source }));
const bySince = (a, b) => String(a.since ?? "~").localeCompare(String(b.since ?? "~"));

const strengthOf = (sources) => (automaticOnly(sources) ? "automatic" : isStrongListing(sources) ? "strong" : "weak");

/**
 * Each list holding the entry, earliest first; `since` is the list's own date when it gives one.
 * strength: "automatic" (only Jam's auto-listing), "strong" (isStrongListing) or "weak".
 */
export function sourcesView(match) {
  const items = details(match).map(sourceItem).sort(bySince);
  return { items, strong: isStrongListing(match.sources), strength: strengthOf(match.sources),
    firstListed: items.find((i) => i.since)?.since ?? null };
}

/** The epoch whose Merkle tree last recorded this entry, against the latest closed epoch. */
export function merkleView(match, epoch) {
  const changeEpoch = match.last_change_epoch ?? null;
  const latestEpoch = epoch?.epoch ?? null;
  return { changeEpoch, latestEpoch, root: epoch?.root ?? null,
    included: changeEpoch !== null && latestEpoch !== null && changeEpoch <= latestEpoch };
}

/** When Jam captured the page it scored, and the HTML's SHA-256; null when Jam never scored one. */
export function evidenceView(match) {
  const r = match.review;
  if (!r?.scored_at) return null;
  return { capturedAt: r.scored_at, htmlSha256: r.html_sha256 ?? null, decidedAt: r.decided_at ?? null,
    automatic: r.automatic === true };
}

/**
 * What the evidence bundle showed (already masked by the lookup): page type and signals, the user
 * agent kept, cloaking hint, final URL and redirects, APK links, listed links and contacts.
 * null when Jam scored no page.
 */
export function bundleView(match) {
  const r = match.review;
  if (!r?.scored_at) return null;
  return { capturedAt: r.scored_at, pageType: categoryText(r.page ?? null), signals: r.page_signals ?? [],
    variant: r.ua ?? null, cloaking: r.ua_differs === true, fetched: r.fetched ?? null, finalUrl: r.final_url ?? null,
    redirects: r.redirects ?? [], apkLinks: r.apk_links ?? [], linkedListed: r.linked_listed ?? [], contacts: r.contacts ?? [] };
}

const linkedItem = (l) => ({ site: String(l.site).replace(/^domain:/, ""), firstSeen: l.first_seen, lastSeen: l.last_seen });

/**
 * The listed risky sites a contact was seen on, earliest first: why a phone, account or wallet was
 * listed without a report of its own. null when it was not listed this way.
 */
export function linkedFromView(match) {
  const items = (match.linked_from ?? []).map(linkedItem);
  return items.length ? items.sort((a, b) => String(a.firstSeen).localeCompare(String(b.firstSeen))) : null;
}

/** mailto link for a false-positive appeal, naming the entry by its canonical key. */
export const appealLink = (key, email = APPEAL_EMAIL) =>
  `mailto:${email}?subject=${encodeURIComponent(`Appeal: ${key}`)}`;

const APPEAL_STATES = new Set(["suspended", "upheld", "overturned"]);

/**
 * The public appeal record (dates and outcome only), or null when the entry was never appealed.
 * paused: the warning is actually off now; an open appeal stops pausing once an outside list or a
 * reviewer lists the entry again (status back to ACTIVE).
 */
export function appealRecordView(match) {
  const a = match.appeal;
  if (!a || !APPEAL_STATES.has(a.state)) return null;
  return { state: a.state, receivedAt: a.received_at ?? null, resolvedAt: a.resolved_at ?? null,
    paused: match.status === "UNDER_REVIEW" };
}

/** "YYYY-MM-DD HH:MM UTC" for timestamps, dates unchanged, null for empty or invalid input. */
export function formatTime(value) {
  if (!value) return null;
  if (DATE_ONLY.test(value)) return value;
  const t = new Date(value);
  return Number.isNaN(t.getTime()) ? null : `${t.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

const isLive = (s) => !s.error && s.status >= 200 && s.status < 400;
const byTime = (a, b) => String(a.captured_at).localeCompare(String(b.captured_at));
const snapshotRows = (value) => (Array.isArray(value) ? value.filter((s) => s && s.captured_at) : []);
const changed = (a, b) => Boolean(a && b) && a !== b;

/** Timeline state of one capture given the previous state and the last live fingerprint. */
function step(acc, s) {
  const event = (state) => ({ at: s.captured_at, state, status: s.status ?? null, error: s.error ?? null });
  if (!isLive(s)) return acc.state === "online" ? { ...acc, state: "offline", events: [...acc.events, event("offline")] } : acc;
  if (acc.state !== "online") return { state: "online", fingerprint: s.fingerprint ?? acc.fingerprint, events: [...acc.events, event("online")] };
  if (changed(acc.fingerprint, s.fingerprint)) return { ...acc, fingerprint: s.fingerprint, events: [...acc.events, event("changed")] };
  return { ...acc, fingerprint: s.fingerprint ?? acc.fingerprint };
}

/**
 * Jam's recaptures of a listed site as state changes: "online" (first seen live, or back),
 * "changed" (different page fingerprint), "offline" (error or HTTP error after being live).
 * current is the latest state, or "never_live". null when there are no snapshots.
 */
export function timelineView(snapshots) {
  const rows = snapshotRows(snapshots).sort(byTime);
  if (!rows.length) return null;
  const end = rows.reduce(step, { state: null, fingerprint: null, events: [] });
  return { events: end.events, current: end.state ?? "never_live", firstChecked: rows[0].captured_at,
    lastChecked: rows.at(-1).captured_at };
}

/** The latest kept screenshot (https only), or null when none was taken, all failed or expired. */
export function screenshotView(snapshots) {
  const shot = snapshotRows(snapshots).filter((s) => /^https:\/\//.test(s.screenshot_url ?? "")).sort(byTime).at(-1);
  return shot ? { url: shot.screenshot_url, capturedAt: shot.captured_at, masked: shot.masked ?? null } : null;
}

/** Everything the verification block needs for one target, or `found: false`. */
export function resultView(match, epoch, key) {
  if (!match) return { found: false, key, epoch };
  return { found: true, key, status: match.status, verdict: verdictView(match), sources: sourcesView(match),
    merkle: merkleView(match, epoch), evidence: evidenceView(match), bundle: bundleView(match), appeal: appealLink(key), appealRecord: appealRecordView(match),
    timeline: timelineView(match.snapshots), screenshot: screenshotView(match.snapshots), linkedFrom: linkedFromView(match) };
}
