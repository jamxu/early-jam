// Interface text in the browser's language, from _locales/<locale>/messages.json (English by default,
// Traditional Chinese for zh-TW). Risk labels, reasons and source names fall back to shared/text.js, the
// site's English wording, for codes the message files do not know yet.

import { LABEL_TEXT, REASON_TEXT, SOURCE_NAMES } from "./shared/text.js";

/** chrome.i18n.getMessage for one parsed messages.json: named placeholders (any case) whose content is
 * $1…$9, and $$ for a literal $. */
export function messageFrom(table, key, subs = []) {
  const entry = table[key];
  if (!entry) return "";
  const named = Object.fromEntries(Object.entries(entry.placeholders ?? {}).map(([k, v]) => [k.toLowerCase(), v.content]));
  const fill = (content) => content.replace(/\$(\d)/g, (_, n) => subs[Number(n) - 1] ?? "");
  return entry.message.replace(/\$\$|\$([A-Za-z0-9_]+)\$/g, (all, name) => (name ? fill(named[name.toLowerCase()] ?? "") : "$"));
}

const getMessage = (key, subs) => globalThis.chrome?.i18n?.getMessage(key, subs) ?? "";

/** The message for `key`, placeholders filled from `subs`; the key itself if it is missing. */
export const t = (key, ...subs) => getMessage(key, subs.map(String)) || key;

const codeText = (prefix, code, fallback) => getMessage(`${prefix}_${String(code).replace(/[^A-Za-z0-9_]/g, "_")}`) || fallback;

export const labelText = (code) => codeText("label", code, LABEL_TEXT[code] ?? code);
export const reasonText = (code) => codeText("reason", code, REASON_TEXT[code] ?? code);

/** Distinct display names for a list entry's source ids, joined for one line of text. */
export const sourcesText = (sources) =>
  [...new Set(sources.map((s) => codeText("source", s, Object.hasOwn(SOURCE_NAMES, s) ? SOURCE_NAMES[s] : s)))].join(" · ");

/** Fills every [data-i18n] element of a page and sets the page language. */
export function localize(doc) {
  for (const el of doc.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  doc.documentElement.lang = t("lang");
}
