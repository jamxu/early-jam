// Personal-data masking for the public result page. The lookup Edge Function masks before it
// answers, so full phone numbers, emails and account IDs never leave the server; URLs lose their
// query and fragment, which can carry per-visit tokens. Pure functions.

import { maskWallet } from "./wallet.js";

const MASK = "•••";
const PHONE_MASK = "•••••"; // fixed width: the masked number does not reveal its length
const PLATFORMS = {
  line: "LINE", telegram: "Telegram", whatsapp: "WhatsApp", signal: "Signal", messenger: "Messenger",
  facebook: "Facebook", instagram: "Instagram", threads: "Threads", x: "X", tiktok: "TikTok",
  reddit: "Reddit", wechat: "WeChat",
};

const maskId = (id) => (id.length >= 8 ? `${id.slice(0, 2)}${MASK}${id.slice(-2)}` : `${id.slice(0, 1)}${MASK}`);
const maskPhone = (n) => `${n.slice(0, 4)}${PHONE_MASK}${n.slice(-3)}`;

function maskEmail(address) {
  const at = address.lastIndexOf("@");
  return `${address.slice(0, 1)}${MASK}${address.slice(at)}`;
}

/** Display form of a canonical key with personal parts hidden; domains stay whole. */
export function maskContact(key) {
  const [kind, ...rest] = key.split(":");
  const value = rest.join(":");
  if (!rest.length) return maskId(key);
  if (kind === "domain") return value;
  if (kind === "email") return maskEmail(value);
  if (kind === "phone") return maskPhone(value);
  const wallet = maskWallet(kind, rest.at(-1));
  if (wallet) return wallet;
  return `${Object.hasOwn(PLATFORMS, kind) ? PLATFORMS[kind] : kind} ${maskId(value)}`;
}

/** Origin and path only, with "?…" when a query or fragment was removed; null for invalid URLs. */
export function stripQuery(url) {
  try {
    const u = new URL(url);
    return `${u.origin}${u.pathname}${u.search || u.hash ? "?…" : ""}`;
  } catch {
    return null;
  }
}

// Old evidence may hold non-string entries; drop them rather than fail the whole lookup.
const strings = (list) => (Array.isArray(list) ? list.filter((x) => typeof x === "string") : []);
const urls = (list) => strings(list).map(stripQuery).filter(Boolean);

/** A lookup_details review with contacts masked and URLs stripped; null stays null. */
export function maskReview(review) {
  if (!review) return null;
  return { ...review, contacts: strings(review.contacts).map(maskContact),
    linked_listed: strings(review.linked_listed).map(maskContact), redirects: urls(review.redirects),
    final_url: typeof review.final_url === "string" ? stripQuery(review.final_url) : null, apk_links: urls(review.apk_links) };
}
