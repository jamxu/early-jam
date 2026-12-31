// Background: check every top-level navigation as it starts. Listed and confirmed scams go to the warning
// page; sites flagged only by Jam's automatic checks get a badge and, with optional site access, a banner
// (respond.js). Chrome MV3 cannot hold a request, so a page may begin loading during a network lookup; the
// local bloom check takes milliseconds and most pages need no lookup at all.

import { hostOf, isAllowed } from "./allow.js";
import { BLOOM_SOURCE, lookup } from "./api.js";
import { loadBrands } from "./brands.js";
import { actionFor, checkPage } from "./decide.js";
import { loadBloom } from "./feed.js";
import { checkPageUrl, copyCheck, dismiss, forget, respond } from "./respond.js";

const DISMISSED = "bannerDismissed"; // storage.session: memory only, gone when the browser closes

function warningUrl(url, match) {
  const params = new URLSearchParams({ u: url, l: match.label, s: (match.sources ?? []).join(",") });
  return chrome.runtime.getURL(`warning.html?${params}`);
}

const check = async (url) => checkPage(url, { bloom: await loadBloom(BLOOM_SOURCE), lookup, brands: await loadBrands() });

async function dismissedMap() {
  return (await chrome.storage.session.get(DISMISSED))[DISMISSED] ?? {};
}

async function updateDismissed(change) {
  await chrome.storage.session.set({ [DISMISSED]: change(await dismissedMap()) });
}

const answer = async (tabId, url, result) =>
  respond({ tabId, url, result, api: chrome, warningUrl, dismissed: await dismissedMap() });

/** Block as early as possible. A banner tried here may still find the previous page, which showBanner
 * refuses (it checks the host), so onPageReady tries again once the new page has a document. */
async function onNavigate({ tabId, frameId, url }) {
  if (frameId !== 0 || (await isAllowed(url))) return;
  await answer(tabId, url, await check(url));
}

/** The browser resets tab badges when a page commits, and the banner needs the new document:
 * set both again here. showBanner's flag keeps it to one banner per page. */
async function onPageReady({ tabId, frameId, url }) {
  if (frameId !== 0) return;
  if (await isAllowed(url)) return chrome.action.setBadgeText({ tabId, text: "" });
  const result = await check(url);
  if (actionFor(result) !== "block") await answer(tabId, url, result);
}

/** Only messages from this extension's own injected banner and guard: "Got it" on a banner, for that tab's
 * site, and the guard's check of a copied text (answered here, on the device). */
function onMessage(message, sender, sendResponse) {
  if (sender.id !== chrome.runtime.id || !sender.tab) return;
  if (message?.type === "jam-copy-check") return void sendResponse(copyCheck(message));
  if (message?.type !== "jam-banner-dismiss") return;
  updateDismissed((map) => dismiss(map, sender.tab.id, hostOf(sender.url ?? sender.tab.url))).catch(report("dismiss"));
}

const report = (what) => (e) => console.warn(`Jam: ${what} failed`, e?.message ?? e);

chrome.webNavigation.onBeforeNavigate.addListener((details) => {
  onNavigate(details).catch(report("page check"));
});
chrome.webNavigation.onDOMContentLoaded.addListener((details) => {
  onPageReady(details).catch(report("banner"));
});
chrome.runtime.onMessage.addListener(onMessage);
chrome.tabs.onRemoved.addListener((tabId) => {
  updateDismissed((map) => forget(map, tabId)).catch(report("tab cleanup"));
});
const MENU_ID = "jam-check-link";

chrome.runtime.onInstalled.addListener(() => {
  loadBloom(BLOOM_SOURCE).catch(report("list download"));
  chrome.contextMenus.create({ id: MENU_ID, title: chrome.i18n.getMessage("menuCheckLink"), contexts: ["link"] });
});

/** Right-click on a link: check it in a small window, on the device like a pasted link. Nothing is sent here. */
chrome.contextMenus.onClicked.addListener(({ menuItemId, linkUrl }) => {
  if (menuItemId !== MENU_ID || !linkUrl) return;
  const url = checkPageUrl(linkUrl, chrome.runtime.getURL);
  chrome.windows.create({ url, type: "popup", width: 400, height: 360 }).catch(report("link check"));
});
