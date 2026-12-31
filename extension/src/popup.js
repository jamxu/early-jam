// Popup: the current page's status from the same local check as navigation, plus a button that sends the
// site (host name only) to Jam for an automatic check and human review. Nothing is sent until it is pressed.
// Also the switch for the suspicious-site banner, which asks for optional site access (a click is required).

import { hostOf } from "./allow.js";
import { BLOOM_SOURCE, lookup, submitSite } from "./api.js";
import { loadBrands } from "./brands.js";
import { checkPage, checkPasted, isReportOnly } from "./decide.js";
import { loadBloom } from "./feed.js";
import { resultUrl, SITE_ORIGINS } from "./respond.js";
import { labelText, localize, reasonText, sourcesText, t } from "./i18n.js";

const $ = (id) => document.getElementById(id);

const suspicious = (match) => (match.lookalike
  ? ["is-caution", t("popupSuspiciousVerdict", labelText("SUSPICIOUS")), t("popupLookalikeDetail", match.brandName)]
  : isReportOnly(match)
  ? ["is-caution", t("popupReportedVerdict", labelText("SUSPICIOUS")), t("popupReportedDetail", sourcesText(match.sources))]
  : ["is-caution", t("popupSuspiciousVerdict", labelText("SUSPICIOUS")), t("popupSuspiciousDetail")]);

const STATUS = {
  warn: (r) => (r.match.label === "SUSPICIOUS"
    ? suspicious(r.match)
    : ["is-danger", t("popupListedVerdict", labelText(r.match.label)), t("listedBy", sourcesText(r.match.sources ?? []))]),
  safe: () => ["is-neutral", t("popupSafeVerdict"), t("popupSafeDetail")],
  skip: () => ["", t("popupSkipVerdict"), t("popupSkipDetail")],
};

function show([tone, verdict, detail], host = "") {
  $("status").className = `status ${tone}`;
  $("verdict").textContent = verdict;
  $("detail").textContent = detail;
  $("host").textContent = host;
}

function showAnalysis(result) {
  const reasons = (result.reasons ?? []).map((r) => Object.assign(document.createElement("li"), { textContent: reasonText(r) }));
  const title = Object.assign(document.createElement("p"), { className: "status-verdict",
    textContent: t("popupSent", labelText(result.label)) });
  const list = reasons.length ? Object.assign(document.createElement("ul"), {}) : document.createElement("p");
  if (reasons.length) list.append(...reasons); else list.textContent = t("popupNoSigns");
  $("analyze-result").replaceChildren(title, list);
}

const SEND_ERRORS = {
  daily_limit: "sendErrorDailyLimit", platform_account: "sendErrorPlatform",
  not_a_site: "sendErrorNotSite", invalid_target: "sendErrorInvalid",
};

/** A warned site links to its result page: the reasons, and how to appeal a mistake. */
function showResultLink(href) {
  $("see-why").href = href;
  $("see-why").hidden = !href;
}

async function runAnalysis(url) {
  const button = $("analyze-btn");
  button.disabled = true;
  button.textContent = t("popupSending");
  try {
    showAnalysis(await submitSite(url));
    button.hidden = true;
  } catch (e) {
    $("analyze-result").textContent = t(SEND_ERRORS[e.message.split(":")[0]] ?? "sendErrorOffline");
    button.disabled = false;
    button.textContent = t("popupSendButton");
  }
}

async function showBannerSwitch() {
  const on = await chrome.permissions.contains({ origins: SITE_ORIGINS });
  $("banner-btn").setAttribute("aria-checked", String(on));
  return on;
}

/** permissions.request must run straight from the click, so nothing is awaited before it. */
function wireBannerSwitch(initial) {
  let isOn = initial;
  $("banner-btn").addEventListener("click", () => {
    const change = isOn ? chrome.permissions.remove({ origins: SITE_ORIGINS }) : chrome.permissions.request({ origins: SITE_ORIGINS });
    change.catch(() => false).then(showBannerSwitch).then((on) => { isOn = on; });
  });
}

const PASTE = {
  warn: (r) => (r.match.lookalike ? ["is-caution", t("popupLookalikeDetail", r.match.brandName)]
    : r.match.label === "SUSPICIOUS"
    ? ["is-caution", t("pasteSuspicious", labelText("SUSPICIOUS"))]
    : ["is-danger", t("pasteListed", labelText(r.match.label))]),
  safe: () => ["", t("pasteSafe")],
  skip: () => ["", t("pasteSkip")],
};

function showPaste([tone, text]) {
  $("paste-result").className = `meta ${tone}`;
  $("paste-result").textContent = text;
}

/** The pasted text is checked like a page: bloom on the device, hash prefixes only on a possible hit. */
let pasteRun = 0; // only the latest check may show its result

async function runPaste(event) {
  event.preventDefault();
  const run = ++pasteRun;
  showPaste(["", t("popupChecking")]);
  const answer = await checkPasted($("paste-input").value, { bloom: await loadBloom(BLOOM_SOURCE), lookup, brands: await loadBrands() })
    .then((result) => PASTE[result.verdict](result), () => ["", t("pasteError")]);
  if (run === pasteRun) showPaste(answer);
}

/** Opened from the right-click menu: only the link check, not the current page (that would be this window). */
function linkMode(link) {
  for (const id of ["status", "analyze", "protection"]) $(id).hidden = true;
  $("paste-input").value = link;
  $("paste-form").requestSubmit();
}

async function main() {
  $("paste-input").placeholder = t("pastePlaceholder");
  $("paste-form").addEventListener("submit", runPaste);
  const link = new URL(location.href).searchParams.get("check");
  if (link) return linkMode(link);
  wireBannerSwitch(await showBannerSwitch());
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const url = tab?.url ?? "";
  try {
    const result = await checkPage(url, { bloom: await loadBloom(BLOOM_SOURCE), lookup, brands: await loadBrands() });
    show(STATUS[result.verdict](result), hostOf(url));
    $("analyze").hidden = result.verdict !== "safe" && !result.match?.lookalike;
    showResultLink(result.verdict === "warn" && !result.match.lookalike ? resultUrl(hostOf(url)) : "");
  } catch {
    show(["", t("popupErrorVerdict"), t("popupErrorDetail")], hostOf(url));
  }
  $("analyze-btn").addEventListener("click", () => runAnalysis(url));
}

localize(document);
$("version").textContent = `v${chrome.runtime.getManifest().version}`;
main();
