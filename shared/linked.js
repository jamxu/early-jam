// Linked-target rule (whitepaper §5.9): targets a homepage points at — link and script hosts,
// form actions, meta refresh, the redirect target, LINE/Telegram IDs, wallet addresses in the text (shared/wallet.js) —
// as canonical keys, so a node can check them against the official list. No I/O of its own:
// the list lookup is injected.
// Popular domains are skipped: the public lists contain a few (twitter.com, bit.ly), and any
// normal page links to them.

import { dropBlocks, htmlText } from "./pagecheck.js";
import { EMAIL, MESSAGING_ID, normalizePhone, parseTarget, URL_TYPE } from "./canonical.js";
import { sha256Hex } from "./hash.js";
import { AUTO_CAP } from "./verdict.js";
import { isStrongListing } from "./listing.js";
import { walletsInText } from "./wallet.js";
import brandData from "./brands.json" with { type: "json" };
import officialData from "./official-contacts.json" with { type: "json" };

export { MIN_LOOSE_SOURCES, STRONG_SOURCES, isStrongListing } from "./listing.js";

export const MAX_LINKED = 200; // bounds the list lookup per page
const ATTR = /\b(?:href|src|action)\s*=\s*["']?\s*([^"'\s>]+)/gi;
const REFRESH = /http-equiv\s*=\s*["']?refresh/gi;
const REFRESH_URL = /url\s*=\s*["']?([^"'\s>;]+)/i;

function absolute(raw, base) {
  try {
    const url = new URL(raw, base);
    return /^https?:$/.test(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

/** URL of a meta refresh tag: the tag around each http-equiv=refresh, found without backtracking. */
function refreshUrls(html) {
  return [...html.matchAll(REFRESH)].map((m) => {
    const start = html.lastIndexOf("<", m.index);
    const end = html.indexOf(">", m.index);
    return REFRESH_URL.exec(html.slice(start, end === -1 ? undefined : end))?.[1];
  }).filter(Boolean);
}

/** Absolute http(s) URLs from href, src, action and meta refresh. */
export function linkUrls(html, base) {
  const raw = [...[...html.matchAll(ATTR)].map((m) => m[1]), ...refreshUrls(html)];
  return [...new Set(raw.map((r) => absolute(r, base)).filter(Boolean))];
}

const domainsOf = (parsed) => parsed.lookupKeys.filter((k) => k.startsWith("domain:")).map((k) => k.slice(7));
const registrable = (parsed) => domainsOf(parsed).at(-1) ?? null;

function keep(parsed, own, popular) {
  if ("error" in parsed) return false;
  const domains = domainsOf(parsed);
  return registrable(parsed) !== own && !domains.some((d) => popular.has(d));
}

/**
 * Canonical targets a fetched homepage points at, excluding its own domain and popular domains.
 * @param {{ url: string, text: string }} page result of fetchPublicText
 * @param {string} pageHost host that was checked
 * @param {Set<string>} popular registrable domains never treated as evidence
 * @returns {{ key: string, type: string, lookupKeys: string[] }[]}
 */
export function linkedTargets(page, pageHost, popular) {
  const own = registrable(parseTarget(pageHost));
  const inputs = [page.url, ...linkUrls(page.text, page.url), ...walletsInText(htmlText(page.text))];
  const byKey = new Map();
  for (const parsed of inputs.map((i) => parseTarget(i))) {
    if (keep(parsed, own, popular) && !byKey.has(parsed.key)) byKey.set(parsed.key, parsed);
  }
  return [...byKey.values()].slice(0, MAX_LINKED).map(({ key, type, lookupKeys }) => ({ key, type, lookupKeys }));
}

/** Keys of linked targets with any lookup key in `listed` (keys of strong list entries). */
export const listedLinks = (linked, listed) =>
  linked.filter((l) => l.lookupKeys.some((k) => listed.has(k))).map((l) => l.key);

/**
 * Subset of keys that are ACTIVE, strongly listed entries, found through a hash-prefix lookup
 * (the lookup_prefixes RPC) so a caller without direct SQL access, the analyze Edge Function,
 * applies the same check as tools/node.mjs listedKeys.
 * @param {string[]} keys canonical keys
 * @param {(prefixes: string[]) => Promise<{ key_hash: string, status: string, sources: string[] }[]>} rpc
 * @returns {Promise<Set<string>>}
 */
export async function prefixListedKeys(keys, rpc) {
  if (!keys.length) return new Set();
  const hashes = await Promise.all(keys.map((k) => sha256Hex(k)));
  const rows = await rpc([...new Set(hashes.map((h) => h.slice(0, 8)))]);
  const strong = new Set(rows.filter((r) => r.status === "ACTIVE" && isStrongListing(r.sources)).map((r) => r.key_hash));
  return new Set(keys.filter((_, i) => strong.has(hashes[i])));
}

// Visible text only: a page could hide a third party's number to get it listed. Best effort:
// CSS-class hiding needs rendering (roadmap batch C), and visible text can frame anyone too, so
// the real guards stay in propagate (pages captured after listing only) and review.
const HIDDEN_ATTR = /\shidden(?=[\s>/=])|\bstyle\s*=\s*["'][^"']*(?:display\s*:\s*none|visibility\s*:\s*hidden)/i;
const TAG_NAME = /^<([a-z][a-z0-9-]*)/i;
const VOID_TAGS = new Set(["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"]);
// End tags browsers infer: left unclosed, these do not hide the rest of the page.
const OPTIONAL_END = new Set(["p", "li", "dt", "dd", "tr", "td", "th", "option", "optgroup", "thead", "tbody", "tfoot"]);

/** Name of an opening tag that hides its content, or null. */
function hiddenTagName(tag) {
  const name = TAG_NAME.exec(tag)?.[1]?.toLowerCase();
  if (!name || VOID_TAGS.has(name)) return null;
  return name === "template" || HIDDEN_ATTR.test(tag) ? name : null;
}

/** Index after the `</name>` closing the element opened before `from`, counting nested same-name
 * tags. Unclosed: the page's end, as browsers hide the rest too, or -1 (not hidden) when the end
 * tag is optional, since browsers close it implicitly. */
function closingEnd(html, name, from) {
  const tags = new RegExp(`<(/?)${name}(?![a-z0-9-])`, "gi");
  tags.lastIndex = from;
  let depth = 1;
  for (let m = tags.exec(html); m; m = tags.exec(html)) {
    depth += m[1] ? -1 : 1;
    if (depth === 0) return html.indexOf(">", tags.lastIndex) + 1 || html.length;
  }
  return OPTIONAL_END.has(name) ? -1 : html.length;
}

/** HTML with hidden elements (hidden attribute, inline display:none or visibility:hidden, <template>)
 * removed. Indices come from the original string: lowercasing can change its length. */
export function dropHidden(html) {
  let out = "";
  let from = 0;
  for (let i = html.indexOf("<"); i !== -1;) {
    const close = html.indexOf(">", i);
    if (close === -1) break;
    const name = hiddenTagName(html.slice(i, close + 1));
    const end = name ? closingEnd(html, name, close + 1) : -1;
    if (end !== -1) { out += `${html.slice(from, i)} `; from = end; }
    i = html.indexOf("<", end !== -1 ? end : close + 1);
  }
  return out + html.slice(from);
}

/** HTML without `<!-- … -->` comments; an unclosed comment hides the rest, as in browsers. */
function dropComments(html) {
  let out = "";
  let from = 0;
  for (let i = html.indexOf("<!--"); i !== -1; i = html.indexOf("<!--", from)) {
    const end = html.indexOf("-->", i + 4);
    out += `${html.slice(from, i)} `;
    from = end === -1 ? html.length : end + 3;
  }
  return out + html.slice(from);
}

const visibleHtml = (html) => dropBlocks(dropComments(dropHidden(html)));

// Taiwan mobiles; Taiwan landlines with a separator after the area code (so order numbers do not
// match) and a valid length (so Japanese or UK local numbers are not read as Taiwan ones); any
// number written with a + country code and at least 10 digits.
const NOT_AFTER = String.raw`(?<![\d+\-/.])`;
const TW_MOBILE = new RegExp(String.raw`${NOT_AFTER}(?:\+886[\s-]?(?:\(0\)[\s-]?|0)?|0)9\d{2}[\s-]?\d{3}[\s-]?\d{3}(?!\d)`, "g");
const TW_LANDLINE = new RegExp(String.raw`${NOT_AFTER}(?:\(0\d{1,3}\)\s?|0\d{1,3}[\s-])\d{3,4}[\s-]?\d{3,4}(?!\d)`, "g");
// Toll-free numbers some banks print 4-2-4 ("0800-30-1313"); separators required, so digit runs do not match.
const TW_TOLL_FREE = new RegExp(String.raw`${NOT_AFTER}080[09][\s-]\d{2}[\s-]\d{4}(?!\d)`, "g");
const INTL = new RegExp(String.raw`${NOT_AFTER}\+[1-9]\d{0,2}[\s-]?(?:\(\d{1,4}\)[\s-]?)?\d{1,4}(?:[\s-]?\d{2,4}){1,4}(?!\d)`, "g");
const TW_LANDLINE_DIGITS = /^0(?:2\d{8}|4\d{7,8}|80[09]\d{6}|[35678]\d{7})$/;
const MIN_INTL_DIGITS = 10;

const digitsOf = (s) => s.replace(/\D/g, "");
/** "+44 (0)20…" → "+44 20…", "+886 0912…" → "+886 912…". */
const dropTrunkZero = (s) => s.replace(/^(\+\d{1,3})[\s-]*\(0\)/, "$1").replace(/^\+886[\s-]*0/, "+886");
const PHONE_RULES = [
  [TW_MOBILE, () => true],
  [TW_LANDLINE, (m) => TW_LANDLINE_DIGITS.test(digitsOf(m))],
  [TW_TOLL_FREE, () => true],
  [INTL, (m) => digitsOf(dropTrunkZero(m)).length >= MIN_INTL_DIGITS],
];

const textPhones = (text) => PHONE_RULES.flatMap(([pattern, ok]) => (text.match(pattern) ?? []).filter(ok))
  .map((m) => normalizePhone(dropTrunkZero(m))).filter(Boolean);

// Emails are found from each "@" with bounded windows: an unbounded pattern rescans the page from
// every position and a 1 MB page would take minutes.
const LOCAL_PART = /[a-z0-9._%+-]{1,64}$/i;
const DOMAIN_PART = /^[a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63}){1,10}/i;
const TLD = /\.[a-z]{2,}$/i;
const FILE_EXT = /\.(?:png|jpe?g|gif|webp|svg|avif|bmp|ico|css|js)$/i;

function emailAt(text, at) {
  const local = LOCAL_PART.exec(text.slice(Math.max(0, at - 64), at))?.[0];
  const domain = DOMAIN_PART.exec(text.slice(at + 1, at + 256))?.[0];
  return local && domain && TLD.test(domain) && !FILE_EXT.test(domain) ? `${local}@${domain}` : null;
}

function textEmails(text) {
  const found = [];
  for (let at = text.indexOf("@"); at !== -1; at = text.indexOf("@", at + 1)) found.push(emailAt(text, at));
  return found.filter(Boolean);
}

const SCHEME_LINK = /\bhref\s*=\s*["']?\s*(tel|mailto):([^"'\s>?]+)/gi;

function decoded(value) {
  try {
    return decodeURIComponent(value);
  } catch {
    return null;
  }
}

/** A tel: link as an E.164 number, a mailto: link as its address; null if malformed. */
function schemeInput(scheme, value) {
  const text = decoded(value);
  return text && (scheme.toLowerCase() === "tel" ? normalizePhone(text) : text);
}

/** Phone and email inputs for parseTarget from visible text plus visible tel: and mailto: links. */
function contactInputs(html) {
  const visible = visibleHtml(html);
  const text = htmlText(visible);
  const links = [...visible.matchAll(SCHEME_LINK)].map(([, scheme, value]) => schemeInput(scheme, value));
  return [...textPhones(text), ...textEmails(text), ...links.filter(Boolean)];
}

// Free mail hosts are popular too, but a mailbox there belongs to whoever opened it.
const FREE_MAIL = new Set(["gmail.com", "googlemail.com", "yahoo.com", "yahoo.com.tw", "yahoo.co.jp", "hotmail.com",
  "outlook.com", "live.com", "msn.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "qq.com",
  "163.com", "126.com", "naver.com", "daum.net", "yandex.ru", "mail.ru", "gmx.com", "zoho.com"]);

/** A popular brand's own mailbox, which clones copy, rather than the scammer's. */
const brandMailbox = (parsed, popular) =>
  parsed.type === EMAIL && popular.has(registrable(parsed)) && !FREE_MAIL.has(registrable(parsed));

// Values that are not anyone's contact (2026-12-26 contact review): link IDs with no letter or digit or
// one character repeated (line.me/ti/p/&, …/xxxx), and North American 555-0100–0199 numbers, reserved for fiction.
const FICTIONAL_PHONE = /^phone:\+1\d{3}55501\d{2}$/;
const placeholderId = (key) => { const id = key.slice(key.indexOf(":") + 1); return !/[\p{L}\p{N}]/u.test(id) || /^(.)\1+$/u.test(id); };

/** A placeholder or a fictional number rather than a real contact. */
export const isPlaceholder = (t) => FICTIONAL_PHONE.test(t.key) || (t.type === MESSAGING_ID && placeholderId(t.key));

/** The page's own domain is not a contact, nor a popular brand's mailbox. */
const keepContact = (parsed, own, popular) => !("error" in parsed) && parsed.type !== URL_TYPE
  && registrable(parsed) !== own && !brandMailbox(parsed, popular);

/**
 * Contact and payment targets on a page: chat and social accounts and wallets from its links,
 * plus phones and emails from its visible text and visible tel:/mailto: links. Not used by the
 * linked-target rule: text contacts have not been measured yet.
 * @returns {{ key: string, type: string, lookupKeys: string[] }[]}
 */
export function pageContacts(page, pageHost, popular) {
  const own = registrable(parseTarget(pageHost));
  const byKey = new Map(linkedTargets(page, pageHost, popular).filter((t) => t.type !== URL_TYPE).map((t) => [t.key, t]));
  for (const parsed of contactInputs(page.text).map((i) => parseTarget(i))) {
    if (keepContact(parsed, own, popular) && !byKey.has(parsed.key)) byKey.set(parsed.key, parsed);
  }
  return [...byKey.values()].filter((t) => !isPlaceholder(t)).slice(0, MAX_LINKED).map(({ key, type, lookupKeys }) => ({ key, type, lookupKeys }));
}

/**
 * Contact and payment targets on a labelled site's page (whitepaper §5.9): phones, chat and
 * social accounts, emails and wallets, each inheriting the site's score capped at SUSPICIOUS
 * until confirmed on its own. Links to other sites are not inherited. Use only on pages of
 * sites already in the list: legitimate pages link social accounts too.
 * @returns {{ key: string, type: string, score: number }[]}
 */
export const inheritedContacts = (page, pageHost, popular, siteScore) =>
  pageContacts(page, pageHost, popular).filter((c) => !isOfficialContact(c))
    .map(({ key, type }) => ({ key, type, score: Math.min(siteScore, AUTO_CAP) }));

const OFFICIAL = {
  keys: new Set(officialData.contacts.flatMap((c) => c.keys)),
  domains: [...officialData.domains, ...Object.values(brandData.brands).flatMap((b) => b.domains)],
  suffixes: officialData.suffixes,
};

const onDomain = (host, d) => host === d || host.endsWith(`.${d}`);

/**
 * An official contact a clone copies from what it impersonates (official-contacts.json, brands.json
 * domains, government mail): never inherited, or the real bank's hotline would be listed.
 */
export function isOfficialContact(target, official = OFFICIAL) {
  if (official.keys.has(target.key)) return true;
  if (target.type !== EMAIL) return false;
  const host = target.key.slice(target.key.lastIndexOf("@") + 1);
  if (FREE_MAIL.has(host)) return false; // brands.json lists gmail.com for Google, but anyone opens a mailbox there
  return official.domains.some((d) => onDomain(host, d)) || official.suffixes.some((s) => host.endsWith(s));
}
