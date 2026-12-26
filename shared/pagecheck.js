// Homepage text classification, ported from gap-check/gapcheck/pagecheck.py.
// Works on raw HTML without running JavaScript.

import brandData from "./brands.json" with { type: "json" };

const SHOP_SIGNALS = {
  cod: ["貨到付款", "取貨付款", "貨到付現"],
  urgency: ["限時", "倒數", "搶購", "下殺", "庫存僅剩", "最後一天"],
  order: ["立即購買", "立即訂購", "馬上訂購", "立即搶購", "我要訂購"],
  line: ["加line", "line客服", "line.me"],
};
const SHOP_MIN = 2;
// One group must be cash on delivery: LINE, "buy now" and countdowns are common on ordinary shops too.
const SHOP_REQUIRED = "cod";
// A one-page shop with two or more vape words is illegal goods, not a scam shop (reviewers retyped all 22 such sites).
const VAPE_TERMS = ["電子煙", "電子菸", "煙彈", "菸彈", "加熱菸", "加熱煙", "霧化彈", "悅刻", "relx"];
const VAPE_MIN = 2;
const AD_CLAIMS = ["根治", "100%有效", "百分百有效", "天見效", "無副作用", "永不復發", "醫師推薦", "藥到病除", "立即見效",
  "威而鋼", "犀利士", "必利勁"]; // prescription drugs sold online count as false ads too
const AD_MIN = 2;
const PAGE_GAMBLING = ["สล็อต", "คาสิโน", "บาคาร่า", "老虎机", "老虎機", "百家乐", "百家樂", "娱乐城", "娛樂城",
  "真人荷官", "casino", "kiss918", "togel", "sbobet", "baccarat", "gacor", "maxwin",
  "ক্যাসিনো", "বেটিং"];
// Words common on news and sports pages (ads, headlines): alone they need a second gambling term.
const GAMBLING_WEAK = ["casino", "baccarat"];
const GAMBLING_MIN_WEAK = 2;
const PAGE_ADULT = ["色情", "无码", "無碼", "黄片", "黃片", "av女优", "av女優", "18禁", "成人影片", "成人视频",
  "成人直播", "裸聊", "porn", "hentai", "bokep"];
// Pages are attacker-controlled, so tag handling is a linear scan rather than the
// backtracking regexes of the Python version (same results on well-formed pages).
const BLOCKS = ["script", "style", "noscript"];
const NAMED = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " };

export function unescapeHtml(text) {
  return text.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (whole, ref) => {
    if (ref[0] !== "#") return NAMED[ref.toLowerCase()] ?? whole;
    const code = ref[1].toLowerCase() === "x" ? parseInt(ref.slice(2), 16) : parseInt(ref.slice(1), 10);
    return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : whole;
  });
}

const isWordChar = (c) => c !== undefined && /[a-z0-9_]/.test(c);

function blockAt(lower, i) {
  return BLOCKS.find((name) => lower.startsWith(name, i + 1) && !isWordChar(lower[i + 1 + name.length])) ?? null;
}

/** End index after the first `</name\s*>` at or after `from`, or -1. */
function closeEnd(lower, name, from) {
  for (let j = lower.indexOf(`</${name}`, from); j !== -1; j = lower.indexOf(`</${name}`, j + 1)) {
    let k = j + name.length + 2;
    while (k < lower.length && /\s/.test(lower[k])) k++;
    if (lower[k] === ">") return k + 1;
  }
  return -1;
}

/** Replace <script>, <style> and <noscript> blocks with a space. Unclosed blocks stay, as with the regex. */
export function dropBlocks(html) {
  const lower = html.toLowerCase();
  const unclosed = new Set();
  let out = "";
  let from = 0;
  for (let i = lower.indexOf("<"); i !== -1;) {
    const name = blockAt(lower, i);
    const end = name && !unclosed.has(name) ? closeEnd(lower, name, i) : -1;
    if (name && end === -1) unclosed.add(name);
    if (end === -1) {
      i = lower.indexOf("<", i + 1);
      continue;
    }
    out += `${html.slice(from, i)} `;
    from = end;
    i = lower.indexOf("<", end);
  }
  return out + html.slice(from);
}

/** Replace every `<…>` (at least one character inside) with a space, like /<[^>]+>/g. */
export function stripTags(text) {
  let out = "";
  let from = 0;
  for (let i = text.indexOf("<"); i !== -1;) {
    const j = text.indexOf(">", i + 1);
    if (j === -1) break;
    if (j === i + 1) {
      i = text.indexOf("<", i + 1);
      continue;
    }
    out += `${text.slice(from, i)} `;
    from = j + 1;
    i = text.indexOf("<", from);
  }
  return out + text.slice(from);
}

export function htmlText(html) {
  return unescapeHtml(stripTags(dropBlocks(html))).split(/\s+/).filter(Boolean).join(" ");
}

const MISSING_MAX_TEXT = 300;
const MISSING = /\b(?:(?:404 |page |file )?not found|page (?:does not|doesn't) exist|domain (?:is )?(?:for sale|parked|already taken))\b|找不到(?:網頁|頁面|页面)|(?:頁面|网页|页面)不存在/i;
const INTERACTIVE = /<(?:form|input|textarea)\b|href=["']?(?:tel:|mailto:|https?:\/\/(?:line\.me|lin\.ee|t\.me|wa\.me))/i;

/**
 * A short page that only says it is not there: not found or parked (a "soft 404"). Pages with a
 * form, input or contact link are never missing: "account suspended, verify now" is phishing.
 */
export function looksMissing(html) {
  const value = String(html ?? "");
  const text = htmlText(value);
  return text.length > 0 && text.length <= MISSING_MAX_TEXT && MISSING.test(text) && !INTERACTIVE.test(value);
}

/** Text plus link targets (so line.me links count), lower-cased, without whitespace. */
function compact(html) {
  const kept = dropBlocks(html);
  const links = [...kept.matchAll(/href=["']([^"']+)/gi)].map((m) => m[1]).join(" ");
  return `${unescapeHtml(stripTags(kept))}${links}`.toLowerCase().replace(/\s+/g, "");
}

const found = (words, text) => words.filter((w) => text.includes(w)).sort();

function gamblingHits(text) {
  const hits = found(PAGE_GAMBLING, text);
  const specific = hits.some((w) => !GAMBLING_WEAK.includes(w));
  return specific || hits.length >= GAMBLING_MIN_WEAK ? hits : [];
}

function shopHit(shop, text) {
  const vape = found(VAPE_TERMS, text);
  return vape.length >= VAPE_MIN ? ["illegal_goods", vape] : ["shop_scam", shop];
}

// Links to other sites: the page is cut at every <a and </a and each piece is searched on its own,
// which stays linear. Hosts are parsed by hand so the result matches the Python version exactly.
const ANCHOR = /<(\/?)a(?=[\t\n\f\r >/])/gi;
const HREF = /[\t\n\f\r ]href[\t\n\f\r ]*=[\t\n\f\r ]*(?:"([^"]*)"|'([^']*)'|([^\t\n\f\r >]+))/i;
const ABSOLUTE = /^ *(?:https?:)?[/\\]{2,}([^/\\?# ]*)/i;
const NON_ASCII = /[^\x00-\x7f]/;
const bareHost = (host) => host.toLowerCase().replace(/\.$/, "").replace(/^www\./, "");

/** Host a link leads to, without user, port and www; "" for relative links, tel: and the like. */
function linkHost(href) {
  const m = ABSOLUTE.exec(unescapeHtml(href).replace(/[\t\r\n]/g, ""));
  return m ? bareHost(m[1].slice(m[1].lastIndexOf("@") + 1).replace(/:[0-9]*$/, "")) : "";
}

/** The same domain, its parents and its subdomains are on-site; so are non-ASCII hosts, which cannot be compared with punycode. */
function isOffSite(anchor, host) {
  const m = HREF.exec(anchor.slice(0, anchor.indexOf(">") + 1));
  const target = m ? linkHost(m[1] ?? m[2] ?? m[3]) : "";
  const own = bareHost(host);
  return target !== "" && !NON_ASCII.test(target) && !onDomain(target, own) && !onDomain(own, target);
}

/** Tags inside comments are not links: blank their "<" but keep the text. Unclosed comments stay as they are. */
function muteComments(html) {
  let out = "";
  let from = 0;
  for (let start = html.indexOf("<!--"); start !== -1; start = html.indexOf("<!--", from)) {
    const end = html.indexOf("-->", start + 2);
    if (end === -1) break;
    out += html.slice(from, start) + html.slice(start, end).replaceAll("<", " ");
    from = end;
  }
  return out + html.slice(from);
}

/** Remove links to other sites with their text. A last link that is never closed stays. */
function dropOffSiteLinks(html, host) {
  const kept = muteComments(dropBlocks(html));
  const marks = [...kept.matchAll(ANCHOR)];
  let out = "";
  let from = 0;
  for (let i = 0; i + 1 < marks.length; i++) {
    const [start, end] = [marks[i].index, marks[i + 1].index];
    if (marks[i][1] || !isOffSite(kept.slice(start, end), host)) continue;
    out += `${kept.slice(from, start)} `;
    from = end;
  }
  return out + kept.slice(from);
}

/** Health claims; with a host, text inside links to other sites is not this site's claim. */
function adClaims(html, text, host) {
  const claims = found(AD_CLAIMS, text);
  return claims.length < AD_MIN || !host ? claims : found(AD_CLAIMS, compact(dropOffSiteLinks(html, host)));
}

/**
 * [riskType, matchedSignals] or null. Priority: shop scam (vapes: illegal goods) > false ad > gambling > adult.
 * @param {string} html
 * @param {string} [host] host the page was finally served from, after redirects
 */
export function pageType(html, host = "") {
  const text = compact(html);
  const shop = Object.keys(SHOP_SIGNALS).filter((k) => SHOP_SIGNALS[k].some((w) => text.includes(w))).sort();
  if (shop.length >= SHOP_MIN && shop.includes(SHOP_REQUIRED)) return shopHit(shop, text);
  const claims = adClaims(html, text, host);
  if (claims.length >= AD_MIN) return ["false_ad", claims];
  const checks = [["gambling", gamblingHits], ["adult", (t) => found(PAGE_ADULT, t)]];
  for (const [risk, match] of checks) {
    const hits = match(text);
    if (hits.length) return [risk, hits];
  }
  return null;
}

// APK downloads: Taiwanese scams push fake investment, delivery and police apps as Android packages.
// The page is split on quote, space and bracket characters first, so long attacker-controlled
// tokens are never backtracked over; an unquoted attribute keeps its name, which is dropped.
const APK = /\.apk(?:[?#]|$)/i;
const ATTR_NAME = /^[a-z-]+=/i;
export const MAX_APK_LINKS = 5;

function httpUrl(raw, base) {
  try {
    const url = new URL(raw, base);
    return /^https?:$/.test(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

/** Absolute http(s) URLs of APK files in links or scripts, in page order, at most MAX_APK_LINKS. */
export function apkLinks(html, base) {
  const tokens = html.split(/["'\s<>()]+/).filter((t) => APK.test(t)).map((t) => t.replace(ATTR_NAME, ""));
  const urls = tokens.map((t) => httpUrl(t, base));
  return [...new Set(urls.filter(Boolean))].slice(0, MAX_APK_LINKS);
}

// Brand phishing: a page whose <title> names a commonly impersonated brand (brands.json),
// served from a domain that brand does not use, with a field asking for a password, card or ID.
const squash = (text) => text.toLowerCase().replace(/\s+/g, "");
const BRANDS = Object.entries(brandData.brands).map(([key, b]) => ({ key, names: b.names.map(squash), domains: b.domains }));
const PASSWORD_FIELD = /type\s*=\s*["']?password/i;
// Page text is compared with spaces removed, so English phrases are written without spaces.
const CREDENTIAL_WORDS = [["card", ["信用卡", "卡號", "cvv", "安全碼", "cardnumber", "securitycode"]],
  ["id", ["身分證字號", "身份證字號"]], ["otp", ["簡訊驗證碼", "verificationcode"]]];

function titleOf(html) {
  const lower = html.toLowerCase();
  const open = lower.indexOf("<title");
  const start = open === -1 ? -1 : lower.indexOf(">", open);
  const end = start === -1 ? -1 : lower.indexOf("</title", start);
  return end === -1 ? "" : squash(unescapeHtml(html.slice(start + 1, end)));
}

const onDomain = (host, d) => host === d || host.endsWith(`.${d}`);
const isUserContent = (host) => brandData.user_content_hosts.some((d) => onDomain(host, d));
const isOfficial = (host, brand) => !isUserContent(host)
  && (host.endsWith(".gov.tw") || brand.domains.some((d) => onDomain(host, d)));

/** True when host is one of the brand's own domains (or a subdomain of one, user-content hosts excepted). */
export function officialFor(host, key) {
  const brand = BRANDS.find((b) => b.key === key);
  return Boolean(brand) && isOfficial(host, brand);
}

function credentialKinds(html) {
  if (!/<input\b/i.test(html)) return [];
  const text = compact(html);
  const words = CREDENTIAL_WORDS.filter(([, list]) => list.some((w) => text.includes(w))).map(([kind]) => kind);
  return PASSWORD_FIELD.test(html) ? ["password", ...words] : words;
}

/** Key of the brand named in the page title when the host is not that brand's own; otherwise null. */
export function brandInTitle(html, host) {
  const title = titleOf(html);
  const brand = title && BRANDS.find((b) => b.names.some((n) => title.includes(n)));
  return brand && !isOfficial(host.toLowerCase(), brand) ? brand.key : null;
}

/** ["phishing", ["brand:<key>", ...credential kinds]] or null. */
export function phishingHit(html, host) {
  const key = brandInTitle(html, host);
  const kinds = key ? credentialKinds(html) : [];
  return kinds.length ? ["phishing", [`brand:${key}`, ...kinds]] : null;
}
