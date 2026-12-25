// Warning page. Reads the blocked address and the list entry from its own URL (set by background.js);
// the page is not web-accessible, so other sites cannot open it with forged parameters.

import { allow, hostOf } from "./allow.js";
import { labelText, localize, sourcesText, t } from "./i18n.js";
import { resultUrl } from "./respond.js";
import { LABEL_TEXT } from "./shared/text.js";

const params = new URLSearchParams(location.search);
const target = params.get("u") ?? "";
const isWeb = /^https?:\/\//i.test(target);

// SUSPICIOUS entries come from Jam's own node-confirmed automatic checks, not from a scam list.
const SUSPICIOUS_COPY = { title: "warnSuspiciousTitle", why: "warnSuspiciousWhy" };
const LISTED_COPY = { title: "warnListedTitle", why: "warnListedWhy" };

function describe() {
  const level = params.get("l");
  const copy = level === "SUSPICIOUS" ? SUSPICIOUS_COPY : LISTED_COPY;
  const label = labelText(Object.hasOwn(LABEL_TEXT, level ?? "") ? level : "DANGEROUS");
  const sources = (params.get("s") ?? "").split(",").filter(Boolean);
  const why = sources.length ? t("warnWhyListedBy", t(copy.why), t("listedBy", sourcesText(sources))) : t(copy.why);
  const title = t(copy.title);
  document.title = `${title} · JamBrowser`;
  document.getElementById("warn-title").textContent = title;
  document.getElementById("host").textContent = hostOf(target) || t("warnUnknownSite");
  document.getElementById("why").append(Object.assign(document.createElement("strong"), { textContent: label }), why);
}

/** Both links open the site's result page, which shows the reasons and how to appeal. */
function linkResult() {
  const href = resultUrl(hostOf(target));
  document.getElementById("links").hidden = !href;
  for (const id of ["see-why", "report"]) document.getElementById(id).href = href;
}

async function closeTab() {
  const tab = await chrome.tabs.getCurrent();
  await chrome.tabs.remove(tab.id);
}

async function openAnyway() {
  await allow(target);
  location.replace(target);
}

localize(document);
describe();
linkResult();
document.getElementById("leave").addEventListener("click", () => closeTab().catch(() => history.back()));
const proceed = document.getElementById("proceed");
proceed.hidden = !isWeb;
proceed.addEventListener("click", () => openAnyway().catch((e) => console.warn("Jam: open anyway failed", e)));
