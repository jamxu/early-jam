import { describe, test } from "node:test";
import assert from "node:assert/strict";

import { skeleton, skeletonHash } from "../shared/fingerprint.js";
import { analyzeDomain } from "../shared/analysis.js";

const page = (title, items) => `<html><head><title>${title}</title><script>var x = "<div>";</script></head><body>
  ${Array.from({ length: items }, (_, i) => `<div class="card"><a href="/p${i}"><img src="a.png"></a><p>${title} ${i}</p></div>`).join("")}
  </body></html>`;

describe("kit fingerprint", () => {
  test("skeleton is the opening tag names in order, ignoring text and script contents", () => {
    assert.deepEqual(skeleton("<DIV class=a><p>hi <b>x</b></p></div><script>'<span>'</script>"), ["div", "p", "b"]);
  });

  test("same template with different text gives the same hash; a different layout does not", async () => {
    const a = await skeletonHash(page("ambrp slot", 10));
    assert.match(a, /^[0-9a-f]{64}$/);
    assert.equal(await skeletonHash(page("brbqz slot", 10)), a);
    assert.notEqual(await skeletonHash(page("ambrp slot", 11)), a);
  });

  test("tiny pages and parking or server default pages get no fingerprint", async () => {
    assert.equal(await skeletonHash("<html><body><h1>welcome</h1></body></html>"), null);
    assert.equal(await skeletonHash(`${page("x", 10)}<script src="//ww38.example.com/park.js"></script>`), null);
    assert.equal(await skeletonHash(`${page("x", 10)}<p>Please access via the domain name.</p>`), null);
    assert.equal(await skeletonHash(`${page("x", 10)}<a href="https://www.namecheap.com/?utm_source=parkingpage">n</a>`), null);
    assert.equal(await skeletonHash(`${page("x", 10)}<title>此網域已經遭到封鎖</title>`), null);
  });

  test("registrar, host and platform placeholder pages seen in captures get no fingerprint", async () => {
    for (const marker of ["<title>porkbun.com | expired domain</title>", "<title>Parked Domain name on Hostinger DNS system</title>",
      "<title>Parking Page</title>", "<title>The domain x.bond is powered by NicNames.com</title>",
      "<title>DNS Resolution Error - Domain Not Found, Or Domain not added</title>", "<title>ConnectYourDomain Error | Wix.com</title>",
      "<title>Codeanywhere is sunsetting</title>", "<title>Index of /</title>", "<title>备案</title>"]) {
      assert.equal(await skeletonHash(`${page("x", 10)}${marker}`), null, marker);
    }
  });

  test("placeholder markers ignore case and whitespace but a normal page keeps its fingerprint", async () => {
    assert.equal(await skeletonHash(`${page("x", 10)}<p>Parked  Domain\n name</p>`), null);
    assert.match(await skeletonHash(page("index of products", 10)), /^[0-9a-f]{64}$/);
  });

  test("pages on a shared site-builder theme get no fingerprint: every blog on that theme shares it", async () => {
    assert.equal(await skeletonHash(`<head><meta content='blogger' name='generator'/></head>${page("x", 10)}`), null);
    assert.equal(await skeletonHash(`<head><meta name="generator" content="Blogger" /></head>${page("x", 10)}`), null);
  });

  test("error responses get no fingerprint: their pages are server templates", async () => {
    assert.equal(await skeletonHash(page("x", 10), 404), null);
    assert.match(await skeletonHash(page("x", 10), 200), /^[0-9a-f]{64}$/);
  });
});

describe("node analysis with the kit rule", () => {
  const MODEL = { weights: {}, threshold: 4.2 };
  const fetchImpl = async (url) => (String(url).includes("rdap.org") ? new Response("{}", { status: 404 })
    : new Response(page("brbqz slot", 10), { status: 200, headers: { "content-type": "text/html" } }));

  test("a page sharing its fingerprint with a strongly listed site adds kit_match", async () => {
    const lookup = async (hash, ownKey) => (hash && ownKey === "domain:brbqz.bond" ? ["domain:ambrp.bond"] : []);
    const { verdict, evidence } = await analyzeDomain("brbqz.bond", "brbqz.bond", { model: MODEL, fetchImpl, kit: { lookup } });
    assert.deepEqual(evidence.kitMatches, ["domain:ambrp.bond"]);
    assert.match(evidence.skeleton, /^[0-9a-f]{64}$/);
    assert.ok(verdict.reasons.includes("kit_match"));
  });

  test("without a kit lookup the rule is off", async () => {
    const { verdict, evidence } = await analyzeDomain("brbqz.bond", "brbqz.bond", { model: MODEL, fetchImpl });
    assert.deepEqual(evidence.kitMatches, []);
    assert.ok(!verdict.reasons.includes("kit_match"));
  });
});
