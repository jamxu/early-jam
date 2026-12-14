// Scam-kit fingerprint (roadmap step 2a): hash of a homepage's opening tag names in order,
// with script/style/noscript contents dropped, so copies of one kit share it despite different
// text. Parking, registrar and server default pages share templates too and are never fingerprinted;
// neither are near-empty pages or non-2xx responses (error pages are server templates).
// Site-builder themes (Blogger) are skipped too: every blog on a theme shares its skeleton, so one
// listed blog would match them all. A shared fingerprint is evidence only next to a strongly listed
// site (tools/node.mjs).

import { sha256Hex } from "./hash.js";
import { dropBlocks } from "./pagecheck.js";
import placeholderData from "./placeholder-signs.json" with { type: "json" };

export const MIN_TAGS = 20;
const TAG = /<([a-z][a-z0-9-]*)/gi;
// Shared with gap-check's pagecheck.py so both sides skip the same placeholder pages.
const BENIGN_TEMPLATES = placeholderData.signs;
// Fingerprint only: pagecheck still scores a scam page hosted on Blogger.
const PLATFORM_THEMES = [/name=["']generator["']content=["']blogger["']/, /content=["']blogger["']name=["']generator["']/];

/** Opening tag names, lower-cased, in document order. */
export const skeleton = (html) => [...dropBlocks(html).matchAll(TAG)].map((m) => m[1].toLowerCase());

const isBenignTemplate = (html) => {
  const compact = html.toLowerCase().replace(/\s+/g, "");
  return BENIGN_TEMPLATES.some((marker) => compact.includes(marker)) || PLATFORM_THEMES.some((re) => re.test(compact));
};

/** Hex SHA-256 of the skeleton, or null for non-2xx, parking/default templates, site-builder themes and pages under MIN_TAGS tags. */
export async function skeletonHash(html, status = 200) {
  if (status < 200 || status > 299 || isBenignTemplate(html)) return null;
  const tags = skeleton(html);
  return tags.length < MIN_TAGS ? null : sha256Hex(tags.join(" "));
}
