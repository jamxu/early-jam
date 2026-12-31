import { describe, test } from "node:test";
import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";

import { checkPage } from "../extension/src/decide.js";
import { buildIndex } from "../shared/lookalike.js";
import { buildBloom } from "../shared/bloom.js";
import { sha256Hex } from "../shared/hash.js";

const json = async (path) => JSON.parse(await readFile(new URL(`../${path}`, import.meta.url), "utf8"));
const brands = buildIndex(await json("shared/brands.json"), await json("shared/popular-domains.json"));

async function deps(listed = []) {
  const hashes = await Promise.all(listed.map((h) => sha256Hex(`domain:${h}`)));
  const calls = [];
  const lookup = async (p) => { calls.push(p); return hashes.map((key_hash) => ({ key_hash, label: "DANGEROUS", status: "ACTIVE", sources: ["165"] })); };
  return { deps: { bloom: buildBloom(hashes.length ? hashes : ["0".repeat(64)]), lookup, brands }, calls };
}

describe("extension look-alike check", () => {
  test("a site not on the list that imitates a brand is suspicious, without any lookup", async () => {
    const { deps: d, calls } = await deps();
    const result = await checkPage("https://shopee-tw.shop/pay", d);
    assert.equal(result.verdict, "warn");
    assert.equal(result.match.label, "SUSPICIOUS");
    assert.equal(result.match.lookalike, "shopee");
    assert.ok(result.match.brandName);
    assert.equal(calls.length, 0);
  });

  test("the list comes first", async () => {
    const { deps: d } = await deps(["shopee-tw.shop"]);
    assert.equal((await checkPage("https://shopee-tw.shop/", d)).match.label, "DANGEROUS");
  });

  test("official sites and pages that are not web pages stay as they were", async () => {
    const { deps: d } = await deps();
    assert.equal((await checkPage("https://shopee.tw/", d)).verdict, "safe");
    assert.equal((await checkPage("chrome://settings", d)).verdict, "skip");
  });

  test("works without the brand data (it failed to load)", async () => {
    const { deps: d } = await deps();
    assert.equal((await checkPage("https://shopee-tw.shop/", { ...d, brands: null })).verdict, "safe");
  });

  test("the extension ships the brand data and uses checkPage", async () => {
    const sync = await readFile(new URL("../tools/sync-shared.mjs", import.meta.url), "utf8");
    for (const f of ["lookalike.js", "brands.json", "popular-domains.json"]) assert.ok(sync.includes(`"${f}"`), f);
    for (const f of ["background.js", "popup.js"]) {
      assert.match(await readFile(new URL(`../extension/src/${f}`, import.meta.url), "utf8"), /checkPage\(/, f);
    }
  });
});

describe("paste and right-click checks (review 2026-12-30)", () => {
  test("give the same look-alike answer as opening the page", async () => {
    const { checkPasted } = await import("../extension/src/decide.js");
    const { deps: d, calls } = await deps();
    const result = await checkPasted("https://shopee-tw.shop/pay", d);
    assert.equal(result.match?.lookalike, "shopee");
    assert.equal(calls.length, 0);
    assert.equal((await checkPasted("0912-345-678", d)).verdict, "safe");
  });

  test("the popup passes the brand data to the paste check", async () => {
    const js = await readFile(new URL("../extension/src/popup.js", import.meta.url), "utf8");
    assert.match(js, /checkPasted\(.*brands: await loadBrands\(\)/);
  });
});

// A look-alike is judged on the device only: the result page knows nothing about it, so no link to it.
describe("look-alike banner links", () => {
  test("bannerView has no result page for a look-alike", async () => {
    const { bannerView } = await import("../extension/src/respond.js");
    const match = { label: "SUSPICIOUS", status: "ACTIVE", sources: ["jam-local"], lookalike: "shopee", brandName: "蝦皮" };
    assert.equal(bannerView(match, "https://shopee-tw.shop/").resultUrl, "");
    assert.ok(bannerView({ ...match, lookalike: undefined }, "https://x.test/").resultUrl);
  });

  test("the banner, the guard and the popup leave out links when there is no result page", async () => {
    const src = async (f) => readFile(new URL(`../extension/src/${f}`, import.meta.url), "utf8");
    assert.match(await src("respond.js"), /view\.resultUrl \? \[link\(/);
    assert.match(await src("guard.js"), /view\.resultUrl \? \[make\("a"/);
    assert.match(await src("popup.js"), /result\.verdict === "warn" && !result\.match\.lookalike/);
  });
});
