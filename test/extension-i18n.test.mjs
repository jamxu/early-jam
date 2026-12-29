// Interface text in English and Traditional Chinese (roadmap batch G, before the store listing). The extension
// follows the browser's language through _locales; every key the code uses exists in both, with the same
// placeholders, and the risk labels and reasons stay in step with shared/text.js (the site's wording).

import { readFile, readdir } from "node:fs/promises";
import { after, describe, test } from "node:test";
import assert from "node:assert/strict";

import { manifest } from "../extension/build.mjs";
import { labelText, localize, messageFrom, reasonText, sourcesText, t } from "../extension/src/i18n.js";
import { bannerView } from "../extension/src/respond.js";
import { LABEL_TEXT, REASON_TEXT, SOURCE_NAMES } from "../shared/text.js";

const SRC = new URL("../extension/src/", import.meta.url);
const read = (path) => readFile(new URL(path, SRC), "utf8");
const messages = async (locale) => JSON.parse(await read(`_locales/${locale}/messages.json`));
const EN = await messages("en");
const ZH = await messages("zh_TW");

/** Puts a fake chrome.i18n for one message table on globalThis, as the browser would. */
function useLocale(table) {
  globalThis.chrome = { i18n: { getMessage: (key, subs) => messageFrom(table, key, subs) } };
}
after(() => { delete globalThis.chrome; });

/** Every t("…") key and data-i18n="…" attribute in the extension's own files. */
async function usedKeys() {
  const files = (await readdir(SRC)).filter((f) => /\.(js|html)$/.test(f));
  const keys = new Set();
  for (const f of files) {
    const source = await read(f);
    for (const [, key] of source.matchAll(/\bt\("([A-Za-z0-9_]+)"/g)) keys.add(key);
    for (const [, key] of source.matchAll(/data-i18n="([A-Za-z0-9_]+)"/g)) keys.add(key);
  }
  return keys;
}

describe("message files", () => {
  test("English and Chinese have the same keys and placeholders", () => {
    assert.deepEqual(Object.keys(ZH).sort(), Object.keys(EN).sort());
    for (const key of Object.keys(EN))
      assert.deepEqual(Object.keys(ZH[key].placeholders ?? {}).sort(), Object.keys(EN[key].placeholders ?? {}).sort(), key);
  });

  test("every key the code uses is defined, and none is empty", async () => {
    const used = await usedKeys();
    assert.ok(used.size > 20, "the scan found the code's keys");
    for (const key of used) assert.ok(EN[key], `missing message ${key}`);
    for (const table of [EN, ZH]) for (const [key, m] of Object.entries(table)) assert.ok(m.message.trim(), key);
  });

  test("the Chinese text is translated, not copied from English", () => {
    const same = Object.keys(EN).filter((k) => EN[k].message === ZH[k].message);
    assert.deepEqual(same, []);
  });

  // 2026-12-29: the user dropped the Beta / 測試版 tag ahead of the 12/26 conditions.
  test("no Beta / 測試版 tag remains in either language", async () => {
    assert.equal(EN.popupTag, undefined);
    assert.equal(ZH.popupTag, undefined);
    for (const table of [EN, ZH]) assert.ok(Object.values(table).every((m) => !/\bBeta\b|測試版/i.test(m.message)));
  });

  // 2026-12-25: the header carries the store name, the tag moves to the footer with the version.
  test("the popup header shows the store name by JamBrowser, and the footer the tag with the version", async () => {
    const html = await read("popup.html");
    const head = html.slice(html.indexOf("<header"), html.indexOf("</header>"));
    assert.match(head, /data-i18n="extName"/);
    assert.match(head, /by JamBrowser/);
    assert.doesNotMatch(head, /popupTag/);
    const foot = html.slice(html.indexOf("<footer"), html.indexOf("</footer>"));
    assert.match(foot, /id="version"/);
    assert.match(await read("popup.js"), /\$\("version"\)\.textContent = `v\$\{chrome\.runtime\.getManifest\(\)\.version\}`/);
  });

  test("the interface names the service JamBrowser, as the website does, never a bare Jam", async () => {
    const bare = /\bJam\b(?!Browser)/;
    for (const [name, table] of [["en", EN], ["zh_TW", ZH]]) {
      const found = Object.keys(table).filter((k) => bare.test(table[k].message));
      assert.deepEqual(found, [], name);
    }
    for (const page of ["popup.html", "warning.html"]) assert.doesNotMatch(await read(page), />[^<]*\bJam\b(?!Browser)[^<]*</, page);
  });

  test("English risk labels and reasons are the site's wording", () => {
    for (const [code, text] of Object.entries(LABEL_TEXT)) assert.equal(EN[`label_${code}`]?.message, text, code);
    for (const [code, text] of Object.entries(REASON_TEXT)) assert.equal(EN[`reason_${code}`]?.message, text, code);
    for (const key of Object.keys(EN).filter((k) => k.startsWith("source_")))
      assert.equal(EN[key].message, SOURCE_NAMES[key.slice(7).replace(/_/g, "-")], key);
  });
});

describe("messageFrom", () => {
  test("fills named placeholders and returns empty for unknown keys, as chrome.i18n does", () => {
    const table = { hi: { message: "Hi $NAME$, $COUNT$ new", placeholders: { name: { content: "$1" }, count: { content: "$2" } } } };
    assert.equal(messageFrom(table, "hi", ["Ann", "3"]), "Hi Ann, 3 new");
    assert.equal(messageFrom(table, "nope"), "");
    const mixed = { cost: { message: "$$$AMOUNT$ total", placeholders: { Amount: { content: "$1" } } } };
    assert.equal(messageFrom(mixed, "cost", ["5"]), "$5 total");
  });
});

describe("text in each language", () => {
  test("labels, reasons and sources in Chinese, unknown codes as they are", () => {
    useLocale(ZH);
    assert.equal(labelText("SUSPICIOUS"), "可疑");
    assert.equal(reasonText("new_domain"), ZH.reason_new_domain.message);
    assert.equal(labelText("SOMETHING_NEW"), "SOMETHING_NEW");
    assert.equal(sourcesText(["tw165", "tw165", "cert-pl"]), `${ZH.source_tw165.message} · CERT Polska`);
  });

  test("the banner and the guard dialogs follow the browser language", () => {
    useLocale(ZH);
    const zh = bannerView({ label: "SUSPICIOUS" }, "https://a.test/");
    assert.equal(zh.title, ZH.bannerTitle.message);
    assert.equal(zh.guard.password[0], ZH.guardPasswordTitle.message);
    assert.equal(zh.lang, "zh-Hant-TW", "injected text carries its language for CJK fonts");
    useLocale(EN);
    const en = bannerView({ label: "SUSPICIOUS" }, "https://a.test/");
    assert.match(en.body, /automatic/i);
    assert.equal(en.labels.gotIt, "Got it");
    assert.deepEqual(Object.keys(en.guard).sort(),
      ["card", "continueAnyway", "goBack", "line", "ok", "password", "seeWhy", "submit", "wallet"]);
  });

  test("t fills placeholders", () => {
    useLocale(ZH);
    assert.equal(t("listedBy", "165"), ZH.listedBy.message.replace("$SOURCES$", "165"));
  });

  test("localize fills every data-i18n element and the page language", () => {
    useLocale(ZH);
    const els = [{ dataset: { i18n: "popupSendButton" }, textContent: "" }];
    const doc = { documentElement: {}, querySelectorAll: () => els };
    localize(doc);
    assert.equal(els[0].textContent, ZH.popupSendButton.message);
    assert.equal(doc.documentElement.lang, "zh-Hant-TW");
  });
});

describe("manifest", () => {
  test("name and description come from _locales, English by default", () => {
    for (const browser of ["chrome", "firefox"]) {
      const m = manifest(browser, "https://example.supabase.co/functions/v1");
      assert.equal(m.default_locale, "en", browser);
      assert.equal(m.name, "__MSG_extName__", browser);
      assert.equal(m.description, "__MSG_extDescription__", browser);
      assert.equal(m.action.default_title, "__MSG_extName__", browser);
    }
    assert.equal(EN.extName.message, "Scam Jammer");
    assert.equal(ZH.extName.message, "詐騙干擾器");
    for (const table of [EN, ZH]) assert.ok(table.extDescription.message.length <= 132);
  });
});
