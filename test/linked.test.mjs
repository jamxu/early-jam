import { describe, test } from "node:test";
import assert from "node:assert/strict";

import { inheritedContacts, isStrongListing, linkUrls, linkedTargets, listedLinks, pageContacts, prefixListedKeys } from "../shared/linked.js";
import { sha256Hex } from "../shared/hash.js";
import { budgetMs, elapsedMs, fastestMs } from "./timing.mjs";
import { popularDomains } from "../tools/popular.mjs";

const keys = (linked) => linked.map((l) => l.key).sort();

describe("link extraction", () => {
  test("collects href, src, form action and meta refresh, resolved against the page URL", () => {
    const html = `<a href="https://line.me/ti/p/~scam01">LINE</a><script src="//cdn.bad.top/x.js"></script>
      <form action="/pay"></form><meta http-equiv="refresh" content="0; url=https://next.example.xyz/">`;
    assert.deepEqual(linkUrls(html, "https://shop.example.com/").sort(), [
      "https://cdn.bad.top/x.js", "https://line.me/ti/p/~scam01", "https://next.example.xyz/", "https://shop.example.com/pay",
    ]);
  });

  test("skips non-web schemes and malformed URLs", () => {
    assert.deepEqual(linkUrls(`<a href="mailto:a@b.com"></a><a href="javascript:void(0)"></a><a href="http://[x"></a>`,
      "https://a.com/"), []);
  });
});

describe("linked targets", () => {
  const page = { url: "https://shop.example.com/", text: "" };

  // Wallet addresses on pages are tested in test/wallet.test.mjs, which stays out of early-jam.
  test("turns links into canonical keys, without the page's own domain", () => {
    const text = `<a href="https://line.me/ti/p/~Scam01">x</a><a href="https://www.example.com/about">self</a>
      <a href="https://pay.bad.top/x">pay</a>`;
    const linked = linkedTargets({ ...page, text }, "shop.example.com", new Set());
    assert.deepEqual(keys(linked), ["domain:pay.bad.top", "line:scam01"]);
    assert.ok(linked.find((l) => l.key === "domain:pay.bad.top").lookupKeys.includes("domain:bad.top"));
  });

  test("ignores links whose domain is popular, so listed big sites never count", () => {
    const text = `<a href="https://bit.ly/abc">t</a><a href="https://cdn.gravatar.com/a.png">g</a>`;
    assert.deepEqual(linkedTargets({ ...page, text }, "shop.example.com", new Set(["bit.ly", "gravatar.com"])), []);
  });

  test("a redirect to another domain counts as a link", () => {
    const linked = linkedTargets({ url: "https://landing.bad.top/", text: "" }, "short.example.com", new Set());
    assert.deepEqual(keys(linked), ["domain:landing.bad.top"]);
  });
});

describe("listed links", () => {
  test("a link matches when any of its lookup keys is listed", () => {
    const linked = [{ key: "domain:pay.bad.top", lookupKeys: ["domain:pay.bad.top", "domain:bad.top"] },
      { key: "line:ok", lookupKeys: ["line:ok"] }];
    assert.deepEqual(listedLinks(linked, new Set(["domain:bad.top"])), ["domain:pay.bad.top"]);
    assert.deepEqual(listedLinks(linked, new Set()), []);
  });
});

describe("strong listing", () => {
  test("a curated source alone is enough; loose sources need a second source", () => {
    assert.equal(isStrongListing(["tw165"]), true);
    assert.equal(isStrongListing(["jam-review"]), true);
    assert.equal(isStrongListing(["blocklistproject-fraud"]), false);
    assert.equal(isStrongListing(["phishing-database"]), false);
    assert.equal(isStrongListing(["phishing-database", "blocklistproject-phishing"]), true);
    assert.equal(isStrongListing([]), false);
  });
});

describe("popular domains", () => {
  test("registrable domains of the top n Tranco rows, deduplicated and sorted", () => {
    const csv = "1,google.com\n2,www.google.com\n3,bit.ly\n4,not a domain\n5,last.example\n";
    assert.deepEqual(popularDomains(csv, 4), ["bit.ly", "google.com"]);
  });
});

describe("prefix-listed keys (analyze Edge Function via lookup_prefixes)", () => {
  const row = async (key, sources, status = "ACTIVE") => ({ key_hash: await sha256Hex(key), status, sources });
  const rpcOf = (rows) => async (prefixes) => {
    rpcOf.calls.push(prefixes);
    return rows;
  };
  rpcOf.calls = [];

  test("keeps keys whose full hash matches an ACTIVE strong listing", async () => {
    const rows = [await row("domain:scam.top", ["tw165"]), await row("domain:loose.top", ["phishing-database"]),
      await row("domain:gone.top", ["tw165"], "REMOVED")];
    const keys = ["domain:scam.top", "domain:loose.top", "domain:gone.top", "domain:clean.com"];
    assert.deepEqual([...await prefixListedKeys(keys, rpcOf(rows))], ["domain:scam.top"]);
  });

  test("sends only 8-hex prefixes, deduplicated", async () => {
    rpcOf.calls = [];
    await prefixListedKeys(["domain:a.top", "domain:a.top"], rpcOf([]));
    assert.equal(rpcOf.calls[0].length, 1);
    assert.match(rpcOf.calls[0][0], /^[0-9a-f]{8}$/);
  });

  test("a prefix collision with another key does not count", async () => {
    const other = await row("domain:other.top", ["tw165"]);
    const hash = await sha256Hex("domain:mine.top");
    const collided = { ...other, key_hash: hash.slice(0, 8) + other.key_hash.slice(8) };
    assert.equal((await prefixListedKeys(["domain:mine.top"], rpcOf([collided]))).size, 0);
  });

  test("no keys means no lookup", async () => {
    rpcOf.calls = [];
    assert.equal((await prefixListedKeys([], rpcOf([]))).size, 0);
    assert.equal(rpcOf.calls.length, 0);
  });
});

describe("inherited contacts (§5.9: a labelled site's contact points inherit its risk)", () => {
  const page = { url: "https://scam.top/", text: `<a href="https://line.me/ti/p/~Pay01">line</a>
    <a href="https://t.me/ScamVIP">tg</a><a href="https://pay.bad.top/x">pay</a>
    <a href="https://www.facebook.com/tr?id=1">pixel</a>` };

  test("keeps contact targets, not links to other sites (payment addresses: test/wallet.test.mjs)", () => {
    const out = inheritedContacts(page, "scam.top", new Set(), 75);
    assert.deepEqual(out.map((c) => c.key).sort(), ["line:pay01", "telegram:scamvip"]);
    assert.deepEqual([...new Set(out.map((c) => c.type))].sort(), ["MESSAGING_ID"]);
  });

  test("score is the site's, capped at SUSPICIOUS", () => {
    assert.ok(inheritedContacts(page, "scam.top", new Set(), 90).every((c) => c.score === 59));
    assert.ok(inheritedContacts(page, "scam.top", new Set(), 45).every((c) => c.score === 45));
  });

  test("includes phones and emails written in the visible page text", () => {
    const text = `${page.text}<p>客服 0912-345-678，信箱 Pay.Help@Gmail.com</p>`;
    const out = inheritedContacts({ ...page, text }, "scam.top", new Set(["gmail.com"]), 75).map((c) => c.key);
    assert.ok(out.includes("phone:+886912345678"));
    assert.ok(out.includes("email:payhelp@gmail.com"));
  });
});

describe("page text contacts (visible phones and emails)", () => {
  const found = (html, popular = new Set()) =>
    keys(pageContacts({ url: "https://scam.top/", text: html }, "scam.top", popular));

  test("Taiwan mobile numbers in common formats, as E.164", () => {
    assert.deepEqual(found("<p>0912-345-678 / 0912 345 678 / 0912345678 / +886 912 345 678 / +886-912-345-679</p>"),
      ["phone:+886912345678", "phone:+886912345679"]);
  });

  test("Taiwan landlines need a separator after the area code; 0800 toll-free numbers too", () => {
    assert.deepEqual(found("<p>(02)2345-6789、04-2234-5678、0800-123-456</p>"),
      ["phone:+886223456789", "phone:+886422345678", "phone:+886800123456"]);
  });

  test("toll-free numbers grouped 4-2-4 (as 0800-30-1313), but not short dates", () => {
    assert.deepEqual(found("<p>客服 0800-30-1313、0809 12 3456，日期 07-11-2026、02-12-2026</p>"),
      ["phone:+886800301313", "phone:+886809123456"]);
  });

  test("international numbers written with a + country code", () => {
    assert.deepEqual(found("<p>Tokyo +81 3-1234-5678, US +1 (206) 773-0093, HK +852 2345 6789</p>"),
      ["phone:+12067730093", "phone:+81312345678", "phone:+85223456789"]);
  });

  test("order numbers, dates, prices, tax IDs and over-long digit runs are not phones", () => {
    assert.deepEqual(found(`<p>訂單編號 20261130123456，日期 2026-11-30，NT$1,299，統編 12345678，
      追蹤碼 09123456789012，數量 +100，代碼 886912345678901</p>`), []);
  });

  test("emails, but not image file names like logo@2x.png", () => {
    assert.deepEqual(found("<p>Service@Scam-Help.net、logo@2x.png、icon@3x.webp</p>"), ["email:service@scam-help.net"]);
  });

  test("links to images with @ in the path are not emails (diversecloth.shop, 2026-12-04)", () => {
    assert.deepEqual(found(`<a href="https://diversecloth.shop/skins/default/banner@2x.png">x</a>
      <a href="/skins/default/logo@3x.webp">y</a><a href="mailto:https://a.shop/b@2x.png">z</a>`), []);
  });

  test("tel: and mailto: links count even when the text does not show them", () => {
    assert.deepEqual(found(`<a href="tel:+1-206-773-0093">call</a><a href="tel:0223456789">call</a>
      <a href="mailto:Help@Fraud.top?subject=hi">mail</a>`),
      ["email:help@fraud.top", "phone:+12067730093", "phone:+886223456789"]);
  });

  test("emails on popular mail hosts are kept; the site's own domain is not a contact", () => {
    assert.deepEqual(found("<p>a.b.c@gmail.com、service@scam.top</p>", new Set(["gmail.com"])), ["email:abc@gmail.com"]);
  });

  test("a popular brand's own mailbox, copied onto a clone, is not a contact (free mail hosts excepted)", () => {
    const popular = new Set(["google.com", "paypal.com", "gmail.com"]);
    assert.deepEqual(found(`<p>support@google.com privacy@paypal.com x@gmail.com</p>
      <a href="mailto:help@paypal.com">m</a>`, popular), ["email:x@gmail.com"]);
  });

  test("a 1 MB page without contacts finishes quickly (no quadratic scans)", () => {
    const pages = ["a".repeat(1_000_000), "a.".repeat(500_000), "+1".repeat(500_000),
      "<div hidden>".repeat(80_000), "<template>".repeat(90_000), "a@".repeat(500_000)];
    const limit = budgetMs(fastestMs(() => found(`<p>${"a ".repeat(500_000)}</p>`)), 2000);
    for (const body of pages) {
      const ms = elapsedMs(() => found(`<p>${body}</p>`));
      assert.ok(ms < limit, `${body.slice(0, 12)}… took ${Math.round(ms)} ms, limit ${Math.round(limit)} ms`);
    }
  });

  test("characters that grow when lowercased do not let hidden content through", () => {
    assert.deepEqual(found("<p>İİİİİİİİ</p><div hidden>0911111111</div><p>0955-555-555</p>"), ["phone:+886955555555"]);
  });

  test("tel: and mailto: links inside hidden elements, scripts or comments are skipped", () => {
    assert.deepEqual(found(`<div hidden><a href="tel:0911111111">x</a></div>
      <script>var s = '<a href="mailto:v@victim.org">';</script><!-- <a href=tel:0922222222> -->`), []);
  });

  test("an unclosed hidden element hides the rest of the page", () => {
    assert.deepEqual(found("<p>0955-555-555</p><div style='display:none'>0911111111<p>0922-222-222</p>"),
      ["phone:+886955555555"]);
  });

  test("an unclosed hidden element whose end tag is optional (p, li…) does not hide the rest", () => {
    assert.deepEqual(found("<p hidden>x<div>客服 0912345678</div>"), ["phone:+886912345678"]);
    assert.deepEqual(found("<ul><li style='display:none'>a<li>0922345678</ul>"), ["phone:+886922345678"]);
  });

  test("dates, serials, foreign local numbers and short + figures are not phones", () => {
    assert.deepEqual(found("<p>2026-01-300 1234、978-01-2345-6789、Tokyo 03-1234-5678、London 020 7946 0958、+1 2020-2021</p>"), []);
  });

  test("a trunk 0 after +886 or written as (0) is dropped", () => {
    assert.deepEqual(found("<p>+886 (0)912 345 678、+886 0912-345-679、+44 (0)20 7946 0958</p>"),
      ["phone:+442079460958", "phone:+886912345678", "phone:+886912345679"]);
  });

  test("hidden elements, scripts and templates are not visible, so they are skipped", () => {
    const html = `<div hidden><p>0911-111-111</p></div>
      <div style="display: none"><div>inner</div><p>0922-222-222</p></div>
      <span style="visibility:hidden">x@hidden.top</span><template><p>0933-333-333</p></template>
      <script>var tel = "0944-444-444";</script><p class="hidden-xs">0955-555-555</p>`;
    assert.deepEqual(found(html), ["phone:+886955555555"]);
  });

  test("keeps link-derived contacts such as LINE and EVM addresses", () => {
    assert.deepEqual(found(`<a href="https://line.me/ti/p/~Pay01">x</a><a href="https://pay.bad.top/">pay</a>`),
      ["line:pay01"]);
  });

  test("a malformed percent escape in a link does not throw", () => {
    assert.deepEqual(found(`<a href="tel:%E0%A4%A">x</a><a href="mailto:a%ZZ@x.top">y</a><p>0912-345-678</p>`),
      ["phone:+886912345678"]);
  });

  test("text contacts do not change the linked-target rule", () => {
    const page = { url: "https://scam.top/", text: "<p>0912-345-678 help@fraud.top</p>" };
    assert.deepEqual(linkedTargets(page, "scam.top", new Set()), []);
  });
});
