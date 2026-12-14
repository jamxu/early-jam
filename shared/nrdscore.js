// Name-only domain score, ported from gap-check/gapcheck/nrdscore.py.
// Weights come from shared/nrd-model.json (gap-check/export_model.py); the JSON also carries
// Python-computed sample scores that the tests compare against.

import { suffixSize } from "./suffixes.js";

const BRAND_SUBSTRINGS = ["myship", "ibon", "fetc", "etag", "shopee", "momo", "pchome", "ezpay", "jkos",
  "twpay", "cathay", "ctbc", "esun", "fubon", "taishin", "familymart", "hilife", "okmart", "chunghwa"];
const BRAND_TOKENS = new Set(["line", "post", "tax", "nhi", "moi", "mof", "hct", "tcat", "ups"]);
const TW_TOKENS = new Set(["tw", "twn", "taiwan"]);
const COM_TW_PATTERNS = ["com-tw", "comtw", "gov-tw", "govtw"];
const CONSONANTS = /[bcdfghjklmnpqrstvwxz]{4,}/;

export function splitName(domain) {
  const labels = domain.split(".");
  const size = suffixSize(labels);
  return [labels.slice(0, -size).join("."), labels.slice(-size).join(".")];
}

const alphaTokens = (label) => new Set(label.split(/[^a-z]+/).filter(Boolean));
const digitTokens = (label) => label.match(/\d+/g) || [];

function lengthBucket(label) {
  const n = label.length;
  if (n <= 6) return "len<=6";
  if (n <= 10) return "len7-10";
  return n <= 15 ? "len11-15" : "len>=16";
}

function keywordFeatures(label) {
  const tokens = alphaTokens(label);
  const found = [];
  if ([...tokens].some((t) => TW_TOKENS.has(t)) || label.includes("taiwan")) found.push("tw_token");
  if (BRAND_SUBSTRINGS.some((b) => label.includes(b)) || [...tokens].some((t) => BRAND_TOKENS.has(t))
      || digitTokens(label).some((d) => d.includes("711"))) found.push("brand");
  if (label.includes("gov")) found.push("gov");
  if (COM_TW_PATTERNS.some((p) => label.includes(p))) found.push("com_tw_imitation");
  return found;
}

function shapeFeatures(label) {
  const found = [lengthBucket(label)];
  const hyphens = (label.match(/-/g) || []).length;
  if (hyphens >= 1) found.push("hyphen");
  if (hyphens >= 2) found.push("hyphen2");
  const hasDigit = /\d/.test(label);
  const hasAlpha = /[a-z]/.test(label);
  if (hasDigit && hasAlpha) found.push("letter_digit_mix");
  if (hasDigit && !hasAlpha) found.push("all_digits");
  if (CONSONANTS.test(label)) found.push("consonant_run4");
  return found;
}

export function features(domain) {
  const [label, tld] = splitName(domain.toLowerCase());
  return new Set([`tld=${tld}`, ...keywordFeatures(label), ...shapeFeatures(label)]);
}

/** Sum of the weights of the features present. */
export function nameScore(domain, weights) {
  let total = 0;
  for (const f of features(domain)) total += weights[f] ?? 0;
  return total;
}

/** Features with non-zero weight, strongest first, for explaining a score. */
export function explainScore(domain, weights) {
  return [...features(domain)]
    .map((f) => [f, weights[f] ?? 0])
    .filter(([, w]) => w !== 0)
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
}
