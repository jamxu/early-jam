import { describe, test } from "node:test";
import assert from "node:assert/strict";
import { maskContact, maskReview, stripQuery } from "../shared/mask.js";

describe("maskContact", () => {
  test("phone keeps the country code and last three digits", () => {
    assert.equal(maskContact("phone:+886912345678"), "+886•••••678");
  });

  test("email keeps the first letter and the domain", () => {
    assert.equal(maskContact("email:service.desk@gmail.com"), "s•••@gmail.com");
  });

  test("chat and social accounts keep the platform and the ends of the ID", () => {
    assert.equal(maskContact("line:scamline88"), "LINE sc•••88");
    assert.equal(maskContact("telegram:abc"), "Telegram a•••");
  });

  test("domains are not personal data and stay as they are", () => {
    assert.equal(maskContact("domain:scam-shop.top"), "scam-shop.top");
  });

  test("the full value never survives masking", () => {
    for (const key of ["phone:+886912345678", "email:victim.name@gmail.com", "line:scamline88"]) {
      assert.ok(!maskContact(key).includes(key.split(":").pop()), key);
    }
  });
});

describe("stripQuery", () => {
  test("drops query and fragment, marking that something was removed", () => {
    assert.equal(stripQuery("https://x.top/go?token=abc#f"), "https://x.top/go?…");
    assert.equal(stripQuery("https://x.top/app.apk"), "https://x.top/app.apk");
  });

  test("invalid URLs are dropped", () => {
    assert.equal(stripQuery("not a url"), null);
  });
});

describe("maskReview", () => {
  test("masks contacts and listed links, strips URLs, keeps the rest", () => {
    const review = { reasons: ["linked_listed"], scored_at: "2026-11-26T08:59:58Z", contacts: ["phone:+886912345678"],
      linked_listed: ["domain:listed.top", "line:scamline88"], redirects: ["http://x.top/?id=1"],
      final_url: "https://x.top/home?u=2", apk_links: ["https://x.top/a.apk?t=3"] };
    assert.deepEqual(maskReview(review), { ...review, contacts: ["+886•••••678"],
      linked_listed: ["listed.top", "LINE sc•••88"], redirects: ["http://x.top/?…"],
      final_url: "https://x.top/home?…", apk_links: ["https://x.top/a.apk?…"] });
  });

  test("non-string entries in old evidence are dropped instead of failing the lookup", () => {
    const masked = maskReview({ contacts: [null, "phone:+886912345678", 42], linked_listed: [{}], redirects: [null] });
    assert.deepEqual(masked.contacts, ["+886•••••678"]);
    assert.deepEqual(masked.linked_listed, []);
    assert.deepEqual(masked.redirects, []);
  });

  test("null review and missing fields pass through", () => {
    assert.equal(maskReview(null), null);
    assert.deepEqual(maskReview({ reasons: [] }), { reasons: [], contacts: [], linked_listed: [], redirects: [], final_url: null, apk_links: [] });
  });
});
