// Look-alike domains: a host that uses a commonly impersonated brand's name (shared/brands.json) without
// being one of that brand's own domains, e.g. shopee-tw.shop or sh0pee.net. Name only, so it runs on the
// device before any page loads; a hit is only "suspicious" and is never sent anywhere.
// The data is passed in (buildIndex) so the extension can load the JSON files with fetch.

import { SHARED_HOSTING_SUFFIXES, suffixSize } from "./suffixes.js";

const MIN_CONTAINS = 5; // shorter brand names (bot, bbc, line, momo) occur in ordinary words
const MIN_MISSPELL = 6;
const MIN_ANYWHERE = 7; // shorter names must start a piece: amanicloud is not icloud, icloudmapfind is
const DIGIT_SWAPS = { 0: "o", 1: "l", 3: "e", 4: "a", 5: "s" };
// Brand words that are also ordinary words (cloud.microsoft, family.com.tw, office.com): they count only next to
// a lure word, as in apple-verify or office-login. Measured on the popular list and a day of new domains (2026-12-30).
const GENERIC = new Set(["cloud", "family", "office", "signal", "apple", "azure", "outlook", "proton", "live", "messenger"]);
const LURE = /login|verify|secure|support|account|update|unlock|refund|wallet|billing|password|signin|auth|alert|mail/;

/** Lower-case letters and digits only, with rn → m, vv → w and the usual digit-for-letter swaps. */
const squash = (text) => text.toLowerCase().replace(/[^a-z0-9]/g, "");
const unswap = (text) => squash(text).replace(/rn/g, "m").replace(/vv/g, "w").replace(/[01345]/g, (d) => DIGIT_SWAPS[d]);

const COUNTRY_SECOND_LEVEL = /^(?:co|com|net|org|gov|edu|ac|or|go)$/;

/** Suffix length: suffixes.js, plus any country's co.xx-style level (co.id, co.th) and shared hosting
 * (pages.dev, vercel.app), where each customer's name is the label in front. */
function suffixLength(labels) {
  const size = suffixSize(labels);
  const n = labels.length;
  if (size === 1 && n > 2 && labels[n - 1].length === 2 && COUNTRY_SECOND_LEVEL.test(labels[n - 2])) return 2;
  return SHARED_HOSTING_SUFFIXES.has(labels.slice(-2).join(".")) && n > 2 ? 2 : size;
}

/** The registrable domain (example.com.tw) and the labels in front of its suffix. */
function parts(host) {
  const labels = host.toLowerCase().replace(/\.$/, "").split(".");
  const size = suffixLength(labels);
  return { registrable: labels.slice(-size - 1).join("."), names: labels.slice(0, -size) };
}

/** Brand words from the brands' own domains (shopee.tw → shopee), long enough to be distinctive. */
export function buildIndex(brandData, popular) {
  const official = new Set();
  const words = new Map();
  for (const [key, brand] of Object.entries(brandData.brands)) {
    for (const domain of brand.domains) {
      official.add(domain);
      const word = squash(parts(domain).names.at(-1) ?? "");
      if (word.length >= MIN_CONTAINS) words.set(word, { key, name: brand.names[0] });
    }
  }
  return { official, popular: new Set(popular), words };
}

const isOwn = (registrable, index) => index.official.has(registrable) || index.popular.has(registrable);

/** True when a and b differ by one inserted, deleted or changed character. */
function oneEdit(a, b) {
  if (Math.abs(a.length - b.length) > 1 || a === b) return false;
  let i = 0;
  while (i < a.length && a[i] === b[i]) i++;
  const [x, y] = [a.slice(i + 1), b.slice(i + 1)];
  return x === y || a.slice(i) === y || x === b.slice(i);
}

/** Ordinary words and five-letter names (ipass in ipassport, hinet in hinetworks) need a lure word. */
const needsLure = (word) => GENERIC.has(word) || word.length < 6;

/** cloud is one letter from icloud and photon from proton: ordinary words are never "misspelled" brands. */
const misspells = (forms, word) => word.length >= MIN_MISSPELL && !GENERIC.has(word) && !isOrdinary(word)
  && forms.some((p) => !GENERIC.has(p) && oneEdit(p, word));
const isOrdinary = (word) => [...GENERIC].some((g) => word.includes(g));

function matchWord(piece, words, hasLure) {
  for (const [word, { key: brand, name }] of words) {
    const forms = [piece, unswap(piece)];
    const contains = forms.some((p) => (word.length >= MIN_ANYWHERE ? p.includes(word) : p.startsWith(word)));
    if (contains && (!needsLure(word) || hasLure)) return { brand, name, reason: "brand_in_name" };
    if (misspells(forms, word)) return { brand, name, reason: "misspelled_brand" };
  }
  return null;
}

/** { brand, name, reason } when `host` imitates a brand, else null. Official and popular domains never match. */
export function lookalikeBrand(host, index) {
  const { registrable, names } = parts(host);
  if (!names.length || isOwn(registrable, index)) return null;
  const pieces = names.flatMap((n) => [squash(n), ...n.split("-").map(squash)]).filter(Boolean);
  const hasLure = LURE.test(names.join("."));
  for (const piece of new Set(pieces)) {
    const hit = matchWord(piece, index.words, hasLure);
    if (hit) return hit;
  }
  return null;
}
