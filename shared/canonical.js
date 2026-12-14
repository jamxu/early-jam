// Target type detection and canonical keys (whitepaper §5.7). Pure functions, no I/O.
// Runs unchanged in the browser, Deno (Edge Functions) and Node.

import { SHARED_HOSTING_SUFFIXES, suffixSize } from "./suffixes.js";
import { parseWallet } from "./wallet.js";

export const URL_TYPE = "URL";
export const EMAIL = "EMAIL";
export const PHONE = "PHONE";
export const MESSAGING_ID = "MESSAGING_ID";

const HOST_LABEL = /^[a-z0-9_]([a-z0-9_-]*[a-z0-9_])?$/;
const GMAIL = new Set(["gmail.com", "googlemail.com"]);
const PLATFORM_PREFIXES = ["line", "telegram", "messenger", "facebook", "instagram", "threads",
  "x", "tiktok", "reddit", "wechat", "signal"];

const result = (type, key, extra = {}) => ({ type, key, lookupKeys: [key], ...extra });
const fail = (error) => ({ error });

/** Lower-case, punycode host via the WHATWG URL parser; null if not a usable public host. */
export function normalizeHost(raw) {
  let host;
  try {
    host = new URL(`http://${raw}`).hostname.replace(/\.$/, "");
  } catch {
    return null;
  }
  const labels = host.split(".");
  if (labels.length < 2 || !labels.every((l) => HOST_LABEL.test(l))) return null;
  return /^\d+$/.test(labels.at(-1)) ? null : host;
}

/** The host and each parent above the registrable domain, skipping shared-hosting parents. */
export function domainKeys(host) {
  const labels = host.split(".");
  const minLabels = suffixSize(labels) + 1;
  const keys = [`domain:${host}`];
  for (let i = 1; labels.length - i >= minLabels; i++) {
    const parent = labels.slice(i).join(".");
    if (SHARED_HOSTING_SUFFIXES.has(parent)) break;
    keys.push(`domain:${parent}`);
  }
  return keys;
}

/** E.164 phone key; Taiwan local numbers (0…) get +886. */
export function normalizePhone(text) {
  const raw = text.replace(/[\s\-().]/g, "");
  if (!/^\+?\d{8,15}$/.test(raw)) return null;
  if (raw.startsWith("+")) return raw;
  if (raw.startsWith("886")) return `+${raw}`;
  return raw.startsWith("0") ? `+886${raw.slice(1)}` : null;
}

function parseEmail(text) {
  // No "/" or ":" before the @, so a link like https://shop/banner@2x.png stays a URL.
  const match = /^([^\s@/:]+)@([^\s@]+)$/.exec(text.replace(/^mailto:/i, ""));
  const host = match && normalizeHost(match[2]);
  if (!host) return null;
  let local = match[1].toLowerCase().split("+")[0];
  if (GMAIL.has(host)) local = local.replace(/\./g, "");
  const key = `email:${local}@${host}`;
  return { type: EMAIL, key, host, lookupKeys: [key, ...domainKeys(host)] };
}

const cleanId = (id) => decodeURIComponent(id).replace(/^[@~]/, "").toLowerCase();

function messaging(platform, id, extraKeys = []) {
  if (!id) return null;
  const key = `${platform}:${cleanId(id)}`;
  return { type: MESSAGING_ID, key, platform, lookupKeys: [key, ...extraKeys.map((p) => `${p}:${cleanId(id)}`)] };
}

function phoneLink(platform, digits) {
  const phone = normalizePhone(digits.startsWith("+") ? digits : `+${digits}`);
  return phone ? { type: PHONE, key: `phone:${phone}`, platform, lookupKeys: [`phone:${phone}`] } : null;
}

// Feature paths that are not account IDs (tracking pixel, share dialogs, posts, …); links to them
// fall back to the platform's own domain.
const NOT_ACCOUNTS = {
  facebook: new Set(["tr", "sharer", "sharer.php", "share", "share.php", "plugins", "dialog", "login", "login.php",
    "watch", "events", "help", "policies", "privacy", "hashtag", "photo.php", "story.php", "permalink.php", "l.php",
    "people", "public", "business", "marketplace", "video", "videos", "posts", "about", "settings", "ads", "reel",
    "gaming", "stories", "messages", "notifications", "friends", "search"]),
  instagram: new Set(["p", "reel", "reels", "explore", "stories", "accounts", "tv", "direct", "about", "legal", "web"]),
  x: new Set(["intent", "share", "home", "i", "search", "hashtag", "explore", "settings", "login"]),
};

const account = (platform, s, extraKeys = []) =>
  (NOT_ACCOUNTS[platform].has((s[0] || "").toLowerCase()) ? null : messaging(platform, s[0], extraKeys));

/** facebook.com/<name>, /profile.php?id=<n>, /pages/<name>/<id> and /groups/<name> are accounts; feature paths are not. */
function facebookLink(s, url) {
  if (s[0] === "profile.php") return messaging("facebook", url.searchParams.get("id"), ["messenger"]);
  if (s[0] === "pages") return messaging("facebook", s[2], ["messenger"]);
  if (s[0] === "groups") return messaging("facebook", s[1]);
  return account("facebook", s, ["messenger"]);
}

// Each rule: host pattern → function(pathSegments, url) returning a parsed target or null.
const PLATFORM_LINKS = [
  [/^line\.me$/, (s) => messaging("line", s.at(-1))],
  [/^(t|telegram)\.me$/, (s) => messaging("telegram", s[0])],
  [/^wa\.me$/, (s) => phoneLink("whatsapp", s[0] || "")],
  [/^signal\.me$/, (_, u) => phoneLink("signal", u.hash.replace(/^#p\//, ""))],
  [/^m\.me$/, (s) => messaging("messenger", s[0], ["facebook"])],
  [/^(www\.)?(facebook\.com|fb\.me)$/, facebookLink],
  [/^(www\.)?(instagram\.com|ig\.me)$/, (s) => account("instagram", s, ["threads"])],
  [/^(www\.)?threads\.(net|com)$/, (s) => messaging("threads", s[0], ["instagram"])],
  [/^(www\.)?(x|twitter)\.com$/, (s) => account("x", s)],
  [/^(www\.)?tiktok\.com$/, (s) => (s[0]?.startsWith("@") ? messaging("tiktok", s[0]) : null)],
  [/^(www\.)?reddit\.com$/, (s) => (/^(u|user|r)$/.test(s[0] || "") && s[1]
    ? messaging("reddit", `${s[0] === "r" ? "r" : "u"}/${s[1]}`) : null)],
];

function parsePlatformLink(url) {
  const segments = url.pathname.split("/").filter(Boolean);
  for (const [hostPattern, parse] of PLATFORM_LINKS) {
    if (hostPattern.test(url.hostname)) return parse(segments, url);
  }
  return null;
}

function parsePrefixed(text) {
  const match = /^([a-z]+):\s*@?(\S+)$/i.exec(text);
  const platform = match && match[1].toLowerCase();
  if (!platform || !PLATFORM_PREFIXES.includes(platform)) return null;
  return messaging(platform, match[2]);
}

function parseUrl(text) {
  let url;
  try {
    url = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : `http://${text}`);
  } catch {
    return null;
  }
  if (!/^https?:$/.test(url.protocol)) return null;
  const host = normalizeHost(url.hostname);
  if (!host) return null;
  const platform = parsePlatformLink(url);
  if (platform) return platform;
  return { type: URL_TYPE, key: `domain:${host}`, host, lookupKeys: domainKeys(host) };
}

/**
 * Detect the target type and build its canonical key plus every key worth looking up.
 * Returns { type, key, lookupKeys, ... } or { error }.
 */
export function parseTarget(input) {
  const text = String(input ?? "").trim();
  if (!text) return fail("empty");
  if (text.length > 2048) return fail("too_long");
  const phone = /^[+\d][\d\s\-().]{6,}$/.test(text) ? normalizePhone(text) : null;
  if (phone) return result(PHONE, `phone:${phone}`);
  return parseWallet(text) || parsePrefixed(text) || parseEmail(text) || parseUrl(text) || fail("unrecognized");
}
