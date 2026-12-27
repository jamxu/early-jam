// Interaction guard on suspicious pages (roadmap batch G): the page stays open, but typing a password or
// card number, sending a form, opening a LINE add-friend link or copying a wallet address asks first.
// The rules are pure functions in extension/src/guard.js; the page behaviour is in extension-guard-page.test.mjs.

import { readFile } from "node:fs/promises";
import { describe, test } from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";

import { copyCheck, dismiss, hookClipboard, respond, showBanner, startGuard } from "../extension/src/respond.js";

const GUARD_URL = new URL("../extension/src/guard.js", import.meta.url);
const guardSource = () => readFile(GUARD_URL, "utf8");

async function loadGuard() {
  const context = { URL };
  vm.runInNewContext(await guardSource(), context);
  return context.jamGuard;
}

describe("guard rules", async () => {
  const guard = await loadGuard();

  test("LINE add-friend links, and nothing else on line.me", () => {
    for (const href of ["https://line.me/ti/p/~scam01", "https://line.me/R/ti/p/@abc123", "https://lin.ee/AbC1234",
      "line://ti/p/@abc123", "https://LINE.ME/ti/p/abc"]) assert.ok(guard.isLineInvite(href), href);
    for (const href of ["https://line.me/en/", "https://www.line.me/", "https://lin.ee/", "https://notline.me/ti/p/x",
      "https://example.com/?u=line.me/ti/p/x", "not a url"]) assert.ok(!guard.isLineInvite(href), href);
  });

  test("card fields by autocomplete or name, not ordinary fields", () => {
    for (const f of [{ autocomplete: "cc-number" }, { autocomplete: "billing cc-csc" }, { name: "card_number" },
      { id: "cardNo" }, { placeholder: "信用卡卡號" }, { name: "cvv" }]) assert.ok(guard.isCardField(f), JSON.stringify(f));
    for (const f of [{ name: "email" }, { autocomplete: "name" }, { id: "phone" }, { placeholder: "Gift card message" }, {}])
      assert.ok(!guard.isCardField(f), JSON.stringify(f));
  });

  test("card numbers are 15 or 16 digits that pass the Luhn check, with spaces or dashes", () => {
    for (const v of ["4111111111111111", "4111 1111 1111 1111", "5500-0000-0000-0004", "378282246310005"])
      assert.ok(guard.isCardNumber(v), v);
    // 4222222222222 is a Luhn-valid 13-digit prefix: no question in the middle of typing a card number.
    for (const v of ["4111111111111112", "0912345678", "1234", "abcd efgh ijkl mnop", "41111111111111111111", "4222222222222"])
      assert.ok(!guard.isCardNumber(v), v);
  });

  test("only a single token of address length is handed on for the wallet check", () => {
    assert.ok(guard.mayBeAddress("bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq"));
    assert.ok(!guard.mayBeAddress("hello world"));
    assert.ok(!guard.mayBeAddress("short"));
    assert.ok(!guard.mayBeAddress("x".repeat(200)));
    assert.ok(!guard.mayBeAddress("two tokens1234567890123456789012345"));
  });

  test("copied text inside a text field comes from its selection; a password field is never read", () => {
    const field = (tagName, type, value, start, end) => ({ tagName, type, value, selectionStart: start, selectionEnd: end });
    const addr = "bc1qar0srrr7xfkvy5l643lydnw9re59gtzzwf5mdq";
    assert.equal(guard.copiedText(field("INPUT", "text", `pay ${addr} now`, 4, 4 + addr.length), ""), addr);
    assert.equal(guard.copiedText(field("TEXTAREA", "textarea", addr, 0, addr.length), ""), addr);
    assert.equal(guard.copiedText(field("INPUT", "password", addr, 0, addr.length), "page text"), "");
    assert.equal(guard.copiedText(field("INPUT", "email", "a@b.c", null, null), "page text"), "page text");
    assert.equal(guard.copiedText({ tagName: "P" }, " page text "), "page text");
    assert.equal(guard.copiedText(null, ""), "");
  });

  test("the guard makes no network request and builds its dialog from text nodes only", async () => {
    const source = await guardSource();
    assert.ok(!/\bfetch\(|XMLHttpRequest|sendBeacon|WebSocket|new Image/.test(source));
    assert.ok(!/innerHTML|outerHTML|insertAdjacentHTML|document\.write/.test(source));
    assert.ok(!/^\s*(import|export)\b/m.test(source), "injected as a classic script");
  });

  test("it only starts on the flagged site", async () => {
    assert.match(await guardSource(), /location\.hostname !== view\.host/);
  });
});

/** Runs hookClipboard as executeScript would: its source, called with the event name, in a page's globals. */
function hookedPage() {
  const events = [];
  class Clipboard { writeText(text) { return Promise.resolve(`written:${text}`); } }
  class CustomEvent { constructor(type, init) { this.type = type; this.detail = init?.detail; } }
  const context = { Clipboard, CustomEvent, navigator: { clipboard: new Clipboard() },
    document: { dispatchEvent: (e) => { events.push([e.type, e.detail]); return true; } } };
  const hook = (name = "jam-copy-test") => vm.runInNewContext(`(${hookClipboard})(${JSON.stringify(name)})`, context);
  return { context, events, hook };
}

describe("hookClipboard (page world)", () => {
  test("a page's writeText still writes, and the text is announced to the guard first", async () => {
    const { context, events, hook } = hookedPage();
    hook();
    assert.equal(await context.navigator.clipboard.writeText("0xabc"), "written:0xabc");
    assert.deepEqual(events, [["jam-copy-test", "0xabc"]]);
  });

  test("injected twice, it announces each copy once, under the latest name the guard was given", async () => {
    const { context, events, hook } = hookedPage();
    hook("jam-copy-first");
    hook("jam-copy-second");
    await context.navigator.clipboard.writeText("abc");
    assert.deepEqual(events, [["jam-copy-second", "abc"]]);
  });

  test("the guard sees exactly the text the clipboard gets, even from an object that changes its string", async () => {
    const { context, events, hook } = hookedPage();
    hook();
    let n = 0;
    const tricky = { toString: () => (n++ ? "0xwallet" : "harmless") };
    assert.equal(await context.navigator.clipboard.writeText(tricky), "written:harmless");
    assert.deepEqual(events, [["jam-copy-test", "harmless"]]);
  });

  test("a page without the Clipboard API is left alone", () => {
    assert.doesNotThrow(() => vm.runInNewContext(`(${hookClipboard})("jam-copy-test")`, {}));
  });

  test("a broken event does not stop the page's own copy", async () => {
    const { context, hook } = hookedPage();
    context.document.dispatchEvent = () => { throw new Error("page broke it"); };
    hook();
    assert.equal(await context.navigator.clipboard.writeText("x"), "written:x");
  });
});

describe("copyCheck", () => {
  test("answers false for anything that is not a short string", () => {
    assert.deepEqual(copyCheck({ text: 42 }), { wallet: false });
    assert.deepEqual(copyCheck({ text: "a".repeat(500) }), { wallet: false });
    assert.deepEqual(copyCheck({ text: "hello" }), { wallet: false });
  });
});

const URL_ = "https://pay.scam-shop.test/cart?id=1";
const suspicious = { verdict: "warn", match: { label: "SUSPICIOUS", status: "ACTIVE", sources: ["jam-auto"] } };

function fakeApi({ granted }) {
  const calls = [];
  const record = (name) => async (...args) => { calls.push([name, ...args]); };
  return { calls, api: {
    tabs: { update: record("tabs.update") },
    action: { setBadgeText: record("badge"), setBadgeBackgroundColor: record("badgeColor") },
    permissions: { contains: async () => granted },
    scripting: { executeScript: record("inject") },
  } };
}

const run = (fake, dismissed = {}) =>
  respond({ tabId: 7, url: URL_, result: suspicious, api: fake.api, warningUrl: () => "warning.html", dismissed });
const injected = (fake) => fake.calls.filter(([n]) => n === "inject").map(([, o]) => o.files?.[0] ?? o.func);

describe("guard wiring", () => {
  test("a suspicious page gets the guard file, then the start call, then the banner; never the warning page", async () => {
    const fake = fakeApi({ granted: true });
    await run(fake);
    assert.deepEqual(injected(fake), ["guard.js", startGuard, hookClipboard, showBanner]);
    assert.ok(!fake.calls.some(([n]) => n === "tabs.update"));
    const start = fake.calls.find(([, o]) => o?.func === startGuard)[1];
    assert.deepEqual(start.target, { tabId: 7 });
    assert.equal(start.args[0].host, "pay.scam-shop.test");
    const hook = fake.calls.find(([, o]) => o?.func === hookClipboard)[1];
    assert.equal(hook.world, "MAIN");
    assert.match(start.args[0].copyEvent, /^jam-copy-[0-9a-f-]{36}$/);
    assert.deepEqual(hook.args, [start.args[0].copyEvent]);
  });

  test("Got it on the banner hides the banner but keeps the guard", async () => {
    const fake = fakeApi({ granted: true });
    await run(fake, dismiss({}, 7, "pay.scam-shop.test"));
    assert.deepEqual(injected(fake), ["guard.js", startGuard, hookClipboard]);
  });

  test("without site access nothing is injected", async () => {
    const fake = fakeApi({ granted: false });
    await run(fake);
    assert.deepEqual(injected(fake), []);
  });

  test("a failed injection does not throw", async () => {
    const fake = fakeApi({ granted: true });
    fake.api.scripting.executeScript = async () => { throw new Error("No tab with id: 7"); };
    await run(fake);
  });

  test("startGuard hands the view to the injected guard and does nothing without it", () => {
    const seen = [];
    globalThis.jamGuard = { install: (view) => seen.push(view) };
    startGuard({ host: "a.test" });
    delete globalThis.jamGuard;
    startGuard({ host: "b.test" });
    assert.deepEqual(seen, [{ host: "a.test" }]);
  });
});
