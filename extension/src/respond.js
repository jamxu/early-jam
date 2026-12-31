// What to do once a top-level page is checked (graded warnings, roadmap batch G). Scams confirmed by a person
// or on a public list open the full warning page. Sites flagged only by Jam's automatic checks (SUSPICIOUS)
// get a toolbar badge and, if the user granted optional site access in the popup, a banner across the top of
// the page; the page is never blocked. Browser APIs are passed in so tests can run without a browser.

import { actionFor, isReportOnly } from "./decide.js";
import { sourcesText, t } from "./i18n.js";
import { parseWallet } from "./shared/wallet.js";

/** Optional site access the popup asks for; without it the extension never touches a page. */
export const SITE_ORIGINS = ["http://*/*", "https://*/*"];
const RESULT_BASE = "https://jambrowser.com/result.html#";
const BADGE_COLOR = "#B26A00";

const hostOf = (url) => { try { return new URL(url).hostname; } catch { return ""; } };

/** A site's result page, where the reasons are shown and appeals are made. The host sits after #, so it never
 * reaches a server. Empty when there is no host to link. */
/** The popup page in "check a link" mode, for a link the user right-clicked; `getURL` is chrome.runtime.getURL. */
export const checkPageUrl = (link, getURL) => getURL(`popup.html?check=${encodeURIComponent(link)}`);

export const resultUrl = (host) => (host ? `${RESULT_BASE}${encodeURIComponent(host)}` : "");

/** Dismissed banners, keyed by tab: one site per tab, cleared when the tab closes. Returns a new map. */
export const dismiss = (map, tabId, host) => ({ ...map, [tabId]: host });
export const wasDismissed = (map, tabId, host) => map[tabId] === host;
export const forget = (map, tabId) => Object.fromEntries(Object.entries(map).filter(([id]) => id !== String(tabId)));

/** The guard's dialogs in the browser's language: [title, body] per kind, then the buttons. */
const guardText = () => ({
  password: [t("guardPasswordTitle"), t("guardPasswordBody")],
  card: [t("guardCardTitle"), t("guardCardBody")],
  submit: [t("guardSubmitTitle"), t("guardSubmitBody")],
  line: [t("guardLineTitle"), t("guardLineBody")],
  wallet: [t("guardWalletTitle"), t("guardWalletBody")],
  goBack: t("guardGoBack"), continueAnyway: t("guardContinue"), ok: t("guardOk"), seeWhy: t("bannerSeeWhy"),
});

const bannerBody = (match) => {
  if (match.lookalike) return t("bannerLookalikeBody", match.brandName);
  return isReportOnly(match) ? t("bannerReportedBody", sourcesText(match.sources)) : t("bannerBody");
};

/** Text and links for the banner and the guard, in the browser's language: injected code has no i18n of
 * its own to rely on. */
export function bannerView(match, url) {
  const host = hostOf(url);
  return {
    host,
    lang: t("lang"),
    title: t("bannerTitle"),
    body: bannerBody(match),
    labels: { seeWhy: t("bannerSeeWhy"), report: t("bannerReport"), gotIt: t("bannerGotIt") },
    guard: guardText(),
    resultUrl: match.lookalike ? "" : resultUrl(host), // a look-alike is judged on the device; the result page has nothing on it
  };
}

const setBadge = (api, tabId, text) => Promise.all([
  api.action.setBadgeText({ tabId, text }),
  text ? api.action.setBadgeBackgroundColor({ tabId, color: BADGE_COLOR }) : null,
]);

const MAX_COPIED = 128;

/** The background's answer to the guard's "is this copied text a wallet address?". The text stays on the
 * device: it comes from this extension's own injected guard and is checked here, never sent anywhere. */
export const copyCheck = ({ text }) =>
  ({ wallet: typeof text === "string" && text.length <= MAX_COPIED && parseWallet(text) !== null });

/** Injected after guard.js; runs in the same isolated world, so it finds the guard guard.js left there. */
export function startGuard(view) {
  globalThis.jamGuard?.install(view);
}

/**
 * Runs in the page's own world (executeScript world MAIN), where a page's "Copy" button calls
 * navigator.clipboard.writeText, which fires no copy event the guard could see. Wraps writeText so the page
 * still copies as before, and first hands the text to the guard as a DOM event named `name`; the guard checks
 * it on the device. Self-contained: executeScript sends only this function's source.
 */
export function hookClipboard(name) {
  const proto = globalThis.Clipboard?.prototype;
  const current = proto?.writeText;
  if (typeof current !== "function") return;
  // Injected again into the same page: keep one wrapper, announce under the name the guard was last given.
  if (current.jamEvent) { current.jamEvent = name; return; }
  const writeText = function (text, ...rest) {
    const copied = String(text); // once, so the guard sees exactly what the clipboard gets
    try { document.dispatchEvent(new CustomEvent(writeText.jamEvent, { detail: copied })); } catch { /* copy anyway */ }
    return current.call(this, copied, ...rest);
  };
  writeText.jamEvent = name;
  proto.writeText = writeText;
}

/** The interaction guard on every suspicious page; "Got it" hides only the banner. A tab closed or
 * navigated meanwhile makes an injection fail; there is then no page to warn on. */
async function showIfAllowed({ tabId, url, result, api, dismissed }) {
  const view = { ...bannerView(result.match, url), copyEvent: `jam-copy-${crypto.randomUUID()}` };
  if (!(await api.permissions.contains({ origins: SITE_ORIGINS }))) return;
  const inject = (what) => api.scripting.executeScript({ target: { tabId }, ...what });
  await inject({ files: ["guard.js"] }).then(() => inject({ func: startGuard, args: [view] }))
    .then(() => inject({ func: hookClipboard, args: [view.copyEvent], world: "MAIN" })).catch(() => {});
  if (wasDismissed(dismissed, tabId, view.host)) return;
  await inject({ func: showBanner, args: [view] }).catch(() => {});
}

/** Block, banner or nothing for the checked page in `tabId`. */
export async function respond({ tabId, url, result, api, warningUrl, dismissed }) {
  const action = actionFor(result);
  if (action === "block") return api.tabs.update(tabId, { url: warningUrl(url, result.match) });
  if (action === "none") return setBadge(api, tabId, "");
  await setBadge(api, tabId, "!");
  return showIfAllowed({ tabId, url, result, api, dismissed });
}

/* Injected into the page with scripting.executeScript, so it must not use anything outside its own body.
   A closed shadow root keeps the page's CSS out and its scripts from reading the banner; text only. */
export function showBanner(view) {
  const ID = "jam-suspicious-banner";
  // A stale check or a redirect can arrive on another site's page; the flag lives in the extension's
  // isolated world, so the page cannot set it to suppress the banner.
  if (location.hostname !== view.host || globalThis.jamBannerShown) return;
  globalThis.jamBannerShown = true;
  const make = (tag, props = {}) => Object.assign(document.createElement(tag), props);
  const host = make("div", { id: ID, lang: view.lang });
  const root = host.attachShadow({ mode: "closed" });
  const style = make("style", { textContent: `
    :host { all: initial; display: block; position: relative; z-index: 2147483647; }
    .bar { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem 1rem; padding: .7rem 1rem;
      background: #FFF4E0; color: #3D2600; border-bottom: 2px solid #B26A00;
      font: 400 14px/1.45 "Helvetica Neue", "Segoe UI", system-ui, sans-serif; box-shadow: 0 6px 18px -10px rgba(0,0,0,.45); }
    .text { flex: 1 1 22rem; margin: 0; } strong { display: block; font-weight: 600; }
    .actions { display: flex; flex-wrap: wrap; align-items: center; gap: .9rem; }
    a { color: #6B3F00; text-underline-offset: 3px; }
    button { border: 0; border-radius: 999px; padding: .45rem 1rem; background: #3D2600; color: #FFF4E0; font: 500 13px/1 "Helvetica Neue", "Segoe UI", system-ui, sans-serif; cursor: pointer; }
    a:focus-visible, button:focus-visible { outline: 2px solid #B26A00; outline-offset: 3px; }
    @media (prefers-color-scheme: dark) { .bar { background: #2B1D06; color: #FFE2B0; } a { color: #FFC266; } button { background: #FFE2B0; color: #2B1D06; } }` });
  const link = (text, href) => make("a", { textContent: text, href, target: "_blank", rel: "noopener noreferrer" });
  const close = make("button", { type: "button", textContent: view.labels.gotIt });
  close.addEventListener("click", () => {
    host.remove();
    Promise.resolve().then(() => chrome.runtime.sendMessage({ type: "jam-banner-dismiss" })).catch(() => {});
  });
  const text = make("p", { className: "text" });
  text.append(make("strong", { textContent: view.title }), view.body);
  const actions = make("div", { className: "actions" });
  actions.append(...(view.resultUrl ? [link(view.labels.seeWhy, view.resultUrl), link(view.labels.report, view.resultUrl)] : []), close);
  const bar = make("div", { className: "bar" });
  bar.setAttribute("role", "alert");
  bar.append(text, actions);
  root.append(style, bar);
  // In the page flow, not fixed over it: the page moves down instead of being covered. Injected before
  // the parser has made <body>, the banner waits for it rather than sit outside the page.
  const place = () => (document.body ?? document.documentElement).prepend(host);
  if (document.body) place(); else document.addEventListener("DOMContentLoaded", place, { once: true });
}
