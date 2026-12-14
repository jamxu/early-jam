// Background: check every top-level navigation as it starts and send listed sites to the warning page.
// Chrome MV3 cannot hold a request, so a page may begin loading during a network lookup; the local
// bloom check takes milliseconds and most pages need no lookup at all.

import { isAllowed } from "./allow.js";
import { BLOOM_URL, lookup } from "./api.js";
import { checkUrl } from "./decide.js";
import { loadBloom } from "./feed.js";

function warningUrl(url, match) {
  const params = new URLSearchParams({ u: url, l: match.label, s: (match.sources ?? []).join(",") });
  return chrome.runtime.getURL(`warning.html?${params}`);
}

async function onNavigate({ tabId, frameId, url }) {
  if (frameId !== 0 || (await isAllowed(url))) return;
  const result = await checkUrl(url, { bloom: await loadBloom(BLOOM_URL), lookup });
  if (result.verdict === "warn") await chrome.tabs.update(tabId, { url: warningUrl(url, result.match) });
}

const report = (what) => (e) => console.warn(`Jam: ${what} failed`, e?.message ?? e);

chrome.webNavigation.onBeforeNavigate.addListener((details) => {
  onNavigate(details).catch(report("page check"));
});
chrome.runtime.onInstalled.addListener(() => {
  loadBloom(BLOOM_URL).catch(report("list download"));
});
