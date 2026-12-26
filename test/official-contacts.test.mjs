import { describe, test } from "node:test";
import assert from "node:assert/strict";

import { normalizePhone, parseTarget } from "../shared/canonical.js";
import { isOfficialContact } from "../shared/linked.js";
import official from "../shared/official-contacts.json" with { type: "json" };
import brandData from "../shared/brands.json" with { type: "json" };

const allKeys = official.contacts.flatMap((c) => c.keys);
const brandDomains = Object.values(brandData.brands).flatMap((b) => b.domains);
const onDomain = (host, d) => host === d || host.endsWith(`.${d}`);

// How a risky page's contacts drop these hotlines (tools/linked-list.mjs siteContacts) is in test/linked-list.test.mjs.
describe("impersonated organisations' real hotlines", () => {
  test("a number printed without area code is covered when linked with 02", () => {
    assert.equal(isOfficialContact({ type: "PHONE", key: `phone:${normalizePhone("02-412-8866")}` }), true);
  });
});

const SOCIAL_HOSTS = { facebook: "www.facebook.com", instagram: "www.instagram.com", x: "x.com" };

describe("official-contacts.json entries", () => {
  test("every key is canonical: phones as normalizePhone gives them, LINE ids as parseTarget gives them", () => {
    for (const key of allKeys) {
      const [kind, value] = [key.slice(0, key.indexOf(":")), key.slice(key.indexOf(":") + 1)];
      if (kind === "phone") assert.equal(`phone:${normalizePhone(value)}`, key, key);
      else if (SOCIAL_HOSTS[kind]) assert.equal(parseTarget(`https://${SOCIAL_HOSTS[kind]}/${value}`).key, key, key);
      else assert.equal(parseTarget(`https://line.me/R/ti/p/@${value}`).key, key, key);
    }
  });

  test("every group names its organisation and an official source page (or the user's confirmation)", () => {
    for (const c of official.contacts) {
      assert.ok(c.org && c.keys.length > 0, JSON.stringify(c));
      if (c.source.startsWith("user-confirmed")) continue;
      const host = new URL(c.source).hostname;
      const ok = host.endsWith(".gov.tw") || brandDomains.some((d) => onDomain(host, d));
      assert.ok(ok, `${c.org}: ${c.source}`);
    }
  });

  test("no number is filed under two organisations (a copy-paste slip would hide a mix-up)", () => {
    const seen = new Map();
    for (const c of official.contacts) {
      for (const k of c.keys) {
        assert.ok(!seen.has(k) || seen.get(k) === c.org, `${k}: ${seen.get(k)} and ${c.org}`);
        seen.set(k, c.org);
      }
    }
  });
});
