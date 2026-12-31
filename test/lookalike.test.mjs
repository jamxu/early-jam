import { describe, test } from "node:test";
import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";

import { buildIndex, lookalikeBrand } from "../shared/lookalike.js";

const json = async (name) => JSON.parse(await readFile(new URL(`../shared/${name}`, import.meta.url), "utf8"));
const index = buildIndex(await json("brands.json"), await json("popular-domains.json"));

describe("lookalikeBrand", () => {
  test("flags a brand name inside an unrelated domain", () => {
    for (const host of ["shopee-tw.shop", "login.esunbank-verify.top", "pay.ctbcbank.co-tw.cc", "cathaybk.com.tw-login.xyz"]) {
      assert.ok(lookalikeBrand(host, index), host);
    }
  });

  test("flags one-letter misspellings and digit swaps of longer brands", () => {
    for (const host of ["shoppee.com", "sh0pee.net", "esunbnk.com", "rnicrosoft-support.com", "faceb00k.help"]) {
      assert.ok(lookalikeBrand(host, index), host);
    }
  });

  test("names the brand that was imitated", () => {
    assert.equal(lookalikeBrand("shopee-tw.shop", index).brand, "shopee");
  });

  test("leaves official domains and their subdomains alone", () => {
    for (const host of ["shopee.tw", "mall.shopee.tw", "www.esunbank.com.tw", "accounts.google.com", "login.microsoftonline.com"]) {
      assert.equal(lookalikeBrand(host, index), null, host);
    }
  });

  test("ignores short brand names that occur in ordinary words", () => {
    for (const host of ["momoko.es", "bbcode.org", "robotics.tw", "online-shop.tw", "linear.app"]) {
      assert.equal(lookalikeBrand(host, index), null, host);
    }
  });
});

// 2026-12-30 measurement: cloud.microsoft and family.com.tw made "cloud" and "family" brand words.
describe("brand words that are ordinary words", () => {
  test("count only next to a lure word", () => {
    for (const host of ["spacecloud.nl", "plantyourfamilytree.com", "quioffice.it", "signalhound.co", "pineapple.shop"]) {
      assert.equal(lookalikeBrand(host, index), null, host);
    }
    for (const host of ["anti-fraud-apple-support.com", "office-login.top", "icloud-verify.help"]) assert.ok(lookalikeBrand(host, index), host);
  });
});

describe("ordinary words next to brand names (2026-12-30 measurement)", () => {
  test("are not look-alikes", () => {
    for (const host of ["amanicloud.com", "zak-cloud.com", "photon-sol.com", "sign-ar.com", "dfamily.co", "familyserviceshub.si", "spikingmail.com"]) {
      assert.equal(lookalikeBrand(host, index), null, host);
    }
  });
});

describe("review findings (2026-12-30)", () => {
  test("looks at the customer's name on shared hosting and on co.xx domains", () => {
    for (const host of ["shopee-login.pages.dev", "esunbank-verify.vercel.app", "shopee-login.co.id", "shopee-pay.co.th"]) {
      assert.ok(lookalikeBrand(host, index), host);
    }
  });

  test("five-letter names need a lure word", () => {
    for (const host of ["ipassport.com", "hinetworks.io"]) assert.equal(lookalikeBrand(host, index), null, host);
    assert.ok(lookalikeBrand("hinet-login.top", index));
  });
});
