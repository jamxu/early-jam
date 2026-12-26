import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";

import { parseTarget, domainKeys, normalizePhone } from "../shared/canonical.js";
import { sha256Hex, prefixOf, fromHex, toHex } from "../shared/hash.js";
import { merkleRoot, merkleProof, verifyProof, sortLeaves, ZERO } from "../shared/merkle.js";
import { nameScore } from "../shared/nrdscore.js";
import { apkLinks, pageType, phishingHit, htmlText } from "../shared/pagecheck.js";
import { safeUrl, fetchPublicBytes, fetchPublicText } from "../shared/safefetch.js";
import { autoVerdict, labelFor } from "../shared/verdict.js";
import { budgetMs, elapsedMs, fastestMs } from "./timing.mjs";
import { SHARED_HOSTING_SUFFIXES } from "../shared/suffixes.js";

const sha = (bytes) => new Uint8Array(createHash("sha256").update(bytes).digest());
const key = (text) => sha(Buffer.from(text));
const MODEL = JSON.parse(readFileSync(new URL("../shared/nrd-model.json", import.meta.url), "utf8"));

describe("parseTarget", () => {
  const cases = [
    ["https://Shop.Example.COM/pay?x=1", "URL", "domain:shop.example.com"],
    ["example.com.tw", "URL", "domain:example.com.tw"],
    ["例子.台灣", "URL", "domain:xn--fsqu00a.xn--kpry57d"],
    ["0912-345-678", "PHONE", "phone:+886912345678"],
    ["+1 (415) 555-0100", "PHONE", "phone:+14155550100"],
    ["Jane.Doe+promo@GMail.com", "EMAIL", "email:janedoe@gmail.com"],
    ["https://diversecloth.shop/skins/default/banner@2x.png", "URL", "domain:diversecloth.shop"],
    ["mailto:Help@Fraud.top", "EMAIL", "email:help@fraud.top"],
    ["https://line.me/ti/p/~ScamVIP", "MESSAGING_ID", "line:scamvip"],
    ["https://t.me/ExampleVIP", "MESSAGING_ID", "telegram:examplevip"],
    ["telegram:@ExampleVIP", "MESSAGING_ID", "telegram:examplevip"],
    ["https://wa.me/886912345678", "PHONE", "phone:+886912345678"],
    ["https://x.com/Scammer", "MESSAGING_ID", "x:scammer"],
    ["https://www.reddit.com/r/FreeCrypto", "MESSAGING_ID", "reddit:r/freecrypto"],
    ["https://www.facebook.com/profile.php?id=100012345", "MESSAGING_ID", "facebook:100012345"],
    ["https://www.facebook.com/groups/CryptoVIP", "MESSAGING_ID", "facebook:cryptovip"],
    ["https://www.facebook.com/tr?id=1&ev=PageView", "URL", "domain:www.facebook.com"],
    ["https://www.facebook.com/sharer/sharer.php?u=x", "URL", "domain:www.facebook.com"],
    ["https://www.instagram.com/p/Cx1/", "URL", "domain:www.instagram.com"],
    ["https://x.com/intent/tweet?text=hi", "URL", "domain:x.com"],
    ["https://www.facebook.com/l.php?u=https%3A%2F%2Fa.top", "URL", "domain:www.facebook.com"],
    ["https://www.facebook.com/pages/Some-Shop/123456789", "MESSAGING_ID", "facebook:123456789"],
  ]; // wallet addresses: test/wallet.test.mjs
  for (const [input, type, canonical] of cases) {
    test(`${input} → ${canonical}`, () => {
      const t = parseTarget(input);
      assert.equal(t.type, type);
      assert.equal(t.key, canonical);
    });
  }

  test("rejects empty, IP addresses and unknown text", () => {
    assert.equal(parseTarget("  ").error, "empty");
    assert.equal(parseTarget("http://192.168.0.1/").error, "unrecognized");
    assert.equal(parseTarget("hello world").error, "unrecognized");
  });

  test("email lookups also cover the sender domain", () => {
    assert.deepEqual(parseTarget("a@mail.scam.com").lookupKeys,
      ["email:a@mail.scam.com", "domain:mail.scam.com", "domain:scam.com"]);
  });

  test("Facebook and Messenger share one identity", () => {
    assert.deepEqual(parseTarget("https://m.me/shop123").lookupKeys, ["messenger:shop123", "facebook:shop123"]);
  });
});

describe("domainKeys", () => {
  test("walks parents down to the registrable domain", () => {
    assert.deepEqual(domainKeys("a.b.example.com"), ["domain:a.b.example.com", "domain:b.example.com", "domain:example.com"]);
    assert.deepEqual(domainKeys("pay.shop.com.tw"), ["domain:pay.shop.com.tw", "domain:shop.com.tw"]);
  });

  test("never climbs to a shared-hosting parent", () => {
    assert.deepEqual(domainKeys("scam.github.io"), ["domain:scam.github.io"]);
  });

  test("phone normalization needs a country code unless local", () => {
    assert.equal(normalizePhone("0223456789"), "+886223456789");
    assert.equal(normalizePhone("12345678"), null);
  });
});

describe("hash", () => {
  test("sha256Hex matches node:crypto and prefix is 8 hex chars", async () => {
    const hex = await sha256Hex("domain:example.com");
    assert.equal(hex, toHex(key("domain:example.com")));
    assert.equal(prefixOf(hex), hex.slice(0, 8));
    assert.deepEqual(fromHex(hex), key("domain:example.com"));
  });
});

describe("sparse Merkle tree", () => {
  const leaves = sortLeaves(Array.from({ length: 50 }, (_, i) => ({ key: key(`k${i}`), value: key(`v${i}`) })));

  test("empty tree is ZERO and one leaf is its leaf hash", () => {
    assert.deepEqual(merkleRoot(sha, []), ZERO);
    assert.notDeepEqual(merkleRoot(sha, leaves.slice(0, 1)), ZERO);
  });

  test("root does not depend on insertion order", () => {
    const shuffled = sortLeaves([...leaves].reverse());
    assert.deepEqual(merkleRoot(sha, shuffled), merkleRoot(sha, leaves));
  });

  test("membership proofs verify and reject a wrong value", () => {
    const root = merkleRoot(sha, leaves);
    for (const leaf of leaves.slice(0, 10)) {
      const proof = merkleProof(sha, leaves, leaf.key);
      assert.ok(verifyProof(sha, root, leaf.key, leaf.value, proof));
      assert.ok(!verifyProof(sha, root, leaf.key, key("forged"), proof));
    }
  });

  test("non-membership proofs verify, and cannot hide a present key", () => {
    const root = merkleRoot(sha, leaves);
    const absent = key("not-in-tree");
    assert.ok(verifyProof(sha, root, absent, null, merkleProof(sha, leaves, absent)));
    const present = leaves[3].key;
    assert.ok(!verifyProof(sha, root, present, null, merkleProof(sha, leaves, present)));
  });

  test("changing one value changes the root", () => {
    const changed = leaves.map((l, i) => (i === 7 ? { ...l, value: key("other") } : l));
    assert.notDeepEqual(merkleRoot(sha, changed), merkleRoot(sha, leaves));
  });

  test("duplicate keys are rejected", () => {
    assert.throws(() => sortLeaves([leaves[0], leaves[0]]), /duplicate/);
  });
});

describe("name score parity with gap-check", () => {
  test(`all ${MODEL.samples.length} Python sample scores match`, () => {
    for (const [domain, expected] of MODEL.samples) {
      assert.ok(Math.abs(nameScore(domain, MODEL.weights) - expected) < 1e-9, domain);
    }
  });
});

describe("phishingHit", () => {
  const login = '<title>蝦皮購物 - 會員登入</title><form><input name="u"><input type="password" name="p"></form>';
  test("a brand in the title with a password field on an unofficial domain is phishing", () => {
    assert.deepEqual(phishingHit(login, "shopee-tw-login.top"), ["phishing", ["brand:shopee", "password"]]);
  });

  test("card or ID fields count as credential fields", () => {
    const html = "<title>中華郵政 包裹改派</title><p>請輸入信用卡號</p><input name=\"c\">";
    assert.deepEqual(phishingHit(html, "post-tw.cc"), ["phishing", ["brand:post", "card"]]);
  });

  test("official domains, their subdomains and .gov.tw sites are never phishing", () => {
    assert.equal(phishingHit(login, "shopee.tw"), null);
    assert.equal(phishingHit(login, "seller.shopee.tw"), null);
    const tax = '<title>財政部 電子發票整合服務平台</title><input type="password">';
    assert.equal(phishingHit(tax, "www.einvoice.nat.gov.tw"), null);
    assert.equal(phishingHit(tax, "taxinfo.gov.tw"), null);
  });

  test("needs both the brand in the title and a credential field", () => {
    assert.equal(phishingHit("<title>蝦皮賣家教學</title><p>文章</p>", "blog.top"), null);
    assert.equal(phishingHit('<title>會員登入</title><input type="password">', "a.top"), null);
    assert.equal(phishingHit('<title>登入</title><p>蝦皮</p><input type="password">', "a.top"), null);
  });
});

describe("phishingHit: civil-society and wider Taiwan brands", () => {
  const page = (title, body = '<input type="password">') => `<title>${title}</title>${body}`;

  test("global login brands on unofficial domains are phishing", () => {
    const cases = [["Sign in - Google Accounts", "google"], ["Proton Mail: Sign in", "proton"],
      ["Sign in to your Microsoft account", "microsoft"], ["Log in to Facebook", "meta"],
      ["Apple ID 登入", "apple"], ["iCloud.com", "apple"], ["Telegram Web", "telegram"], ["WhatsApp Web", "whatsapp"],
      ["Signal Messenger 驗證", "signal"], ["BBC News 會員登入", "bbc"], ["Amnesty International login", "amnesty"],
      ["臺灣銀行 個人網路銀行", "bot"], ["台灣大哥大 會員登入", "taiwanmobile"], ["悠遊卡 會員專區", "easycard"]];
    for (const [title, key] of cases) {
      assert.deepEqual(phishingHit(page(title), "login-verify.top"), ["phishing", [`brand:${key}`, "password"]], title);
    }
  });

  test("the same pages on the brand's own domains are not phishing", () => {
    const cases = [["Sign in - Google Accounts", "accounts.google.com"], ["Gmail", "mail.google.com.tw"],
      ["Proton Mail: Sign in", "account.proton.me"], ["Sign in to your Microsoft account", "login.live.com"],
      ["Log in to Facebook", "www.facebook.com"], ["Instagram", "www.instagram.com"], ["Apple ID 登入", "appleid.apple.com"],
      ["Telegram Web", "web.telegram.org"], ["Telegram: Contact @x", "telegram.me"], ["Microsoft Bing", "www.bing.com"], ["WhatsApp Web", "web.whatsapp.com"], ["Signal Messenger", "signal.org"],
      ["臺灣銀行 個人網路銀行", "ebank.bot.com.tw"]];
    for (const [title, host] of cases) assert.equal(phishingHit(page(title), host), null, host);
  });

  test("brand names do not fire on ordinary words that contain them", () => {
    for (const title of ["Trading Signals Pro - Login", "BBCode editor login", "Proton therapy center",
      "Telegraph reader login", "Metaverse club login", "Apple pie recipes members", "信用卡安全支付",
      "高鐵假期 會員登入", "悠遊卡自動加值 申請", "Outlook Web App",
      "Hybrid Multicloud App Security | F5"]) {
      assert.equal(phishingHit(page(title), "a.top"), null, title);
    }
  });

  test("English verification-code and card-number prompts count as credential fields", () => {
    const otp = page("Telegram Web", '<p>Enter the verification code we sent</p><input name="code">');
    assert.deepEqual(phishingHit(otp, "telegram-web.top"), ["phishing", ["brand:telegram", "otp"]]);
    const card = page("Apple ID", '<p>Card number</p><input name="c">');
    assert.deepEqual(phishingHit(card, "apple-id.top"), ["phishing", ["brand:apple", "card"]]);
  });
});

describe("brands.json", () => {
  const BRAND_DATA = JSON.parse(readFileSync(new URL("../shared/brands.json", import.meta.url), "utf8")).brands;
  const entries = Object.entries(BRAND_DATA);

  test("names and domains are lower-case, trimmed and non-empty", () => {
    for (const [key, b] of entries) {
      assert.ok(b.names.length && b.domains.length, key);
      for (const v of [...b.names, ...b.domains]) assert.equal(v, v.trim().toLowerCase(), `${key}: ${v}`);
    }
  });

  test("domains are not shared hosting (registrable domains: test/ct-filter.test.mjs)", () => {
    for (const [key, b] of entries) {
      for (const d of b.domains) assert.ok(!SHARED_HOSTING_SUFFIXES.has(d), `${key}: ${d}`);
    }
  });

  test("no brand name contains another brand's name, so the first match never hides a brand", () => {
    const named = entries.flatMap(([key, b]) => b.names.map((n) => [key, n.replace(/\s+/g, "")]));
    for (const [ka, a] of named) {
      for (const [kb, b] of named) assert.ok(ka === kb || !a.includes(b), `${ka}:${a} contains ${kb}:${b}`);
    }
  });

  test("user-content hosts are never official, so phishing hosted there is still flagged", () => {
    const login = '<title>Sign in - Google Accounts</title><input type="password">';
    for (const host of ["sites.google.com", "docs.google.com", "forms.google.com"]) {
      assert.deepEqual(phishingHit(login, host), ["phishing", ["brand:google", "password"]], host);
    }
    const onedrive = '<title>OneDrive - shared file</title><input type="password">';
    assert.deepEqual(phishingHit(onedrive, "onedrive.live.com"), ["phishing", ["brand:microsoft", "password"]]);
    assert.deepEqual(phishingHit(onedrive, "evil.sharepoint.com"), ["phishing", ["brand:microsoft", "password"]]);
  });

  test("covers the civil-society services named in the OTF principles", () => {
    for (const key of ["google", "signal", "proton", "microsoft", "meta", "apple", "whatsapp", "telegram"]) {
      assert.ok(BRAND_DATA[key], key);
    }
  });
});

describe("apkLinks", () => {
  test("finds APK download links in attributes and scripts, absolute and capped", () => {
    const html = '<a href="/dl/app.apk">下載</a><a href="https://cdn.x.top/b.APK?v=2">b</a>'
      + "<script>location.href='https://x.top/police.apk'</script>";
    assert.deepEqual(apkLinks(html, "https://shop.top/"),
      ["https://shop.top/dl/app.apk", "https://cdn.x.top/b.APK?v=2", "https://x.top/police.apk"]);
    const many = Array.from({ length: 9 }, (_, i) => `<a href="/a${i}.apk">a</a>`).join("");
    assert.equal(apkLinks(many, "https://shop.top/").length, 5);
  });

  test("ignores text mentions and look-alike extensions", () => {
    assert.deepEqual(apkLinks('<p>如何安裝 APK</p><a href="/apk-guide">x</a><a href="/x.apkg">y</a>', "https://a.top/"), []);
  });
});

describe("pageType", () => {
  test("one-page shop needs two signal groups, one of them cash on delivery", () => {
    assert.deepEqual(pageType("<p>貨到付款 限時搶購</p><a href='https://line.me/x'>客服</a>"), ["shop_scam", ["cod", "line", "urgency"]]);
    assert.equal(pageType("<p>限時優惠</p>"), null);
    assert.equal(pageType("<p>限時搶購 立即購買</p><a href='https://line.me/x'>客服</a>"), null);
  });

  test("a one-page shop selling vapes is illegal goods, not a scam shop", () => {
    assert.deepEqual(pageType("<h1>RELX 悅刻 煙彈</h1><p>全館貨到付款</p><a href='https://line.me/x'>客服</a>"),
      ["illegal_goods", ["relx", "悅刻", "煙彈"]]);
    assert.deepEqual(pageType("<p>服飾 3C 電子煙 限時搶購 全館貨到付款</p>"), ["shop_scam", ["cod", "urgency"]]);
    assert.equal(pageType("<p>電子煙危害健康，加熱菸、煙彈都有尼古丁</p>"), null);
  });

  test("graphic violence words are not a page type", () => {
    assert.equal(pageType("<p>獵奇 斬首影片 血腥 虐殺 屍體</p>"), null);
  });

  test("false ad ignores text inside links to other sites", () => {
    const link = (href) => `<p>假髮專賣</p><a href="${href}">根治落髮 無副作用</a>`;
    assert.equal(pageType(link("https://other.com/x"), "a.tw"), null);
    assert.equal(pageType(link("https://nota.tw/"), "a.tw"), null);
    for (const href of ["/x", "#top", "https://www.a.tw/x", "//shop.a.tw/"]) {
      assert.deepEqual(pageType(link(href), "a.tw"), ["false_ad", ["根治", "無副作用"]], href);
    }
    assert.ok(pageType(link("https://other.com/x")), "without a host every link counts");
    assert.equal(pageType('<a href="https://o.com/">百家樂</a>', "a.tw")[0], "gambling");
  });

  test("hostile 1 MB pages are processed in linear time", () => {
    // Quadratic backtracking on 1 MB takes minutes; the shared NAS runner has taken over 500 ms
    // for the linear case under load (2026-11-30), so the limit scales with a linear baseline.
    const limit = budgetMs(fastestMs(() => pageType("a ".repeat(500_000))), 2000);
    for (const unit of ["<", "<script ", "<a", "</script x", "<style>", "<a href='//o.com'>", " href="]) {
      const page = `根治無副作用<a${unit.repeat(Math.ceil(1_000_000 / unit.length))}`;
      const ms = elapsedMs(() => pageType(page, "a.tw"));
      assert.ok(ms < limit, `${JSON.stringify(unit)} took ${Math.round(ms)} ms, limit ${Math.round(limit)} ms`);
    }
  });

  test("hostile link targets are processed in linear time", () => {
    const limit = budgetMs(fastestMs(() => pageType("a ".repeat(500_000))), 2000);
    for (const [head, unit, tail] of [["//a", ".", "x"], ["x", "'", "y"], ["//a", ":1", "x"], ["", " ", "x"]]) {
      const page = `根治無副作用<a href="${head}${unit.repeat(100_000)}${tail}">x</a>`;
      const ms = elapsedMs(() => pageType(page, "a.tw"));
      assert.ok(ms < limit, `${JSON.stringify(unit)} took ${Math.round(ms)} ms, limit ${Math.round(limit)} ms`);
    }
    const comments = `根治無副作用<a>${"<!-- ".repeat(200_000)}`;
    assert.ok(elapsedMs(() => pageType(comments, "a.tw")) < limit);
  });

  test("tag handling matches the regex version on edge cases", () => {
    assert.equal(htmlText("<p>a</p><>b<x<y>c"), "a <>b c");
    assert.equal(htmlText("<SCRIPT type=x>hide</script ><p>show</p>"), "show");
    assert.equal(htmlText("<scripts>keep</scripts>"), "keep");
    assert.equal(htmlText("<script>unclosed <b>bold</b>"), "unclosed bold");
  });

  test("ignores script text and decodes entities", () => {
    assert.equal(pageType("<script>casino</script><p>hello</p>"), null);
    assert.equal(pageType("<p>Football results. Ad: casino bonus</p>"), null);
    assert.deepEqual(pageType("<p>Live casino and baccarat</p>"), ["gambling", ["baccarat", "casino"]]);
    assert.deepEqual(pageType("<title>สล็อตอันดับ 1</title>"), ["gambling", ["สล็อต"]]);
    assert.equal(htmlText("<p>A&amp;B&#33;</p>"), "A&B!");
  });
});

describe("safefetch", () => {
  test("blocks private, local and non-default-port targets", () => {
    for (const bad of ["http://localhost/", "http://10.0.0.1/", "http://[::1]/", "http://a.internal/",
      "ftp://example.com/", "http://example.com:8080/", "http://user:pw@example.com/", "http://intranet/"]) {
      assert.equal(safeUrl(bad), null, bad);
    }
    assert.ok(safeUrl("https://example.com/path"));
  });

  test("trailing dots and wildcard-DNS names do not bypass the guard", () => {
    for (const bad of ["http://localhost./", "http://metadata.google.internal./", "http://x.localhost../",
      "http://127.0.0.1.nip.io/", "http://10.0.0.1.sslip.io/"]) {
      assert.equal(safeUrl(bad), null, bad);
    }
  });

  test("a malformed redirect location ends the fetch instead of throwing", async () => {
    const fake = async () => new Response(null, { status: 302, headers: { location: "http://[bad" } });
    assert.deepEqual(await fetchPublicText("https://example.com/", { fetchImpl: fake }), { error: "blocked_address" });
  });

  test("re-validates redirects and stops at a private hop", async () => {
    const fake = async () => new Response(null, { status: 302, headers: { location: "http://127.0.0.1/admin" } });
    assert.deepEqual(await fetchPublicText("https://example.com/", { fetchImpl: fake }), { error: "blocked_address" });
  });

  test("records every redirect hop before the final page", async () => {
    const fake = async (url) => (String(url) === "https://example.com/"
      ? new Response(null, { status: 301, headers: { location: "https://www.example.com/" } })
      : String(url) === "https://www.example.com/"
        ? new Response(null, { status: 302, headers: { location: "https://pay.other.top/x" } })
        : new Response("<p>ok</p>", { status: 200 }));
    const r = await fetchPublicText("https://example.com/", { fetchImpl: fake });
    assert.equal(r.url, "https://pay.other.top/x");
    assert.deepEqual(r.redirects, ["https://example.com/", "https://www.example.com/"]);
  });

  test("sends the given user agent", async () => {
    let sent;
    const fake = async (_url, init) => { sent = init.headers["User-Agent"]; return new Response("x", { status: 200 }); };
    const r = await fetchPublicText("https://example.com/", { fetchImpl: fake, userAgent: "UA-test" });
    assert.equal(sent, "UA-test");
    assert.deepEqual(r.redirects, []);
  });

  test("fetches raw bytes with their content type", async () => {
    const fake = async () => new Response(new Uint8Array([0, 255, 1]), { status: 200, headers: { "content-type": "image/x-icon" } });
    const r = await fetchPublicBytes("https://example.com/favicon.ico", { fetchImpl: fake });
    assert.deepEqual([...r.bytes], [0, 255, 1]);
    assert.equal(r.contentType, "image/x-icon");
  });

  test("a body that stalls or is cut midway is an error, not an exception", async () => {
    for (const [name, error] of [["TimeoutError", "timeout"], ["NetworkError", "unreachable"]]) {
      const fake = async () => new Response(new ReadableStream({
        start(c) { c.enqueue(new TextEncoder().encode("<p>half")); },
        pull(c) { c.error(new DOMException("cut", name)); },
      }), { status: 200 });
      assert.deepEqual(await fetchPublicText("https://example.com/", { fetchImpl: fake }), { error });
    }
  });

  test("the time limit also ends a body that keeps trickling", async () => {
    const server = createServer((_req, res) => {
      res.write("<p>half");
      const drip = setInterval(() => res.write(" "), 20);
      res.on("close", () => clearInterval(drip));
    });
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    const local = `http://127.0.0.1:${server.address().port}/`;
    try {
      const r = await fetchPublicText("https://example.com/", { fetchImpl: (_url, init) => fetch(local, init),
        limits: { maxBytes: 1_000_000, timeoutMs: 200, maxRedirects: 0 } });
      assert.deepEqual(r, { error: "timeout" });
    } finally {
      server.closeAllConnections();
      server.close();
    }
  });

  test("truncates the body at maxBytes", async () => {
    const fake = async () => new Response("x".repeat(5000), { status: 200, headers: { "content-type": "text/html" } });
    const r = await fetchPublicText("https://example.com/", { fetchImpl: fake, limits: { maxBytes: 100, timeoutMs: 1000, maxRedirects: 1 } });
    assert.equal(r.text.length, 100);
  });
});

describe("autoVerdict", () => {
  test("labels follow §5.6 bands", () => {
    assert.deepEqual([0, 20, 40, 60, 80].map(labelFor), ["NO_KNOWN_RISK", "LOW_RISK", "SUSPICIOUS", "DANGEROUS", "CRITICAL"]);
  });

  test("never exceeds SUSPICIOUS, even with every signal", () => {
    const v = autoVerdict({ nameScore: 9, ageDays: 2, page: ["shop_scam", ["cod", "line"]] });
    assert.equal(v.score, 59);
    assert.equal(v.label, "SUSPICIOUS");
    assert.deepEqual(v.reasons, ["name_pattern_strong", "page_shop_scam", "new_domain"]);
  });

  test("vape shops warn like gambling pages", () => {
    assert.deepEqual(autoVerdict({ page: ["illegal_goods", ["relx", "煙彈"]] }),
      { score: 50, label: "SUSPICIOUS", reasons: ["page_illegal_goods"] });
  });

  test("a link to a listed target is a signal of its own, still capped", () => {
    assert.deepEqual(autoVerdict({ linkedListed: ["domain:bad.top"] }), { score: 55, label: "SUSPICIOUS", reasons: ["linked_listed"] });
    assert.equal(autoVerdict({ linkedListed: ["domain:bad.top"], ageDays: 1, nameScore: 9 }).score, 59);
  });

  test("no signal means no known risk, and youth alone adds nothing", () => {
    assert.deepEqual(autoVerdict({ nameScore: -1, ageDays: 3 }), { score: 10, label: "NO_KNOWN_RISK", reasons: ["new_domain"] });
  });
});
