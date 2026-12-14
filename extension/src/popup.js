// Popup: the current page's status from the same local check as navigation, plus an opt-in
// automatic analysis. Only the analysis sends the full address, and only after the button is pressed.

import { hostOf } from "./allow.js";
import { analyze, BLOOM_URL, lookup } from "./api.js";
import { checkUrl } from "./decide.js";
import { loadBloom } from "./feed.js";
import { LABEL_TEXT, REASON_TEXT, sourceText } from "./shared/text.js";

const $ = (id) => document.getElementById(id);

const STATUS = {
  warn: (r) => ["is-danger", `${LABEL_TEXT[r.match.label]}: on known scam lists`, `Listed by ${sourceText(r.match.sources ?? [])}.`],
  safe: () => ["is-safe", "Not on Jam's list", "That is not a safety verdict: new scams appear every day."],
  skip: () => ["", "Not a web page", "Jam checks http and https pages."],
};

function show([tone, verdict, detail], host = "") {
  $("status").className = `status ${tone}`;
  $("verdict").textContent = verdict;
  $("detail").textContent = detail;
  $("host").textContent = host;
}

function showAnalysis(result) {
  const reasons = (result.reasons ?? []).map((r) => Object.assign(document.createElement("li"), { textContent: REASON_TEXT[r] ?? r }));
  const title = Object.assign(document.createElement("p"), { className: "status-verdict",
    textContent: `${LABEL_TEXT[result.label] ?? result.label} (automatic check, pending review)` });
  const list = reasons.length ? Object.assign(document.createElement("ul"), {}) : document.createElement("p");
  if (reasons.length) list.append(...reasons); else list.textContent = "No warning signs found automatically.";
  $("analyze-result").replaceChildren(title, list);
}

async function runAnalysis(url) {
  const button = $("analyze-btn");
  button.disabled = true;
  button.textContent = "Analyzing…";
  try {
    showAnalysis(await analyze(url));
    button.hidden = true;
  } catch (e) {
    $("analyze-result").textContent = e.message === "daily_limit"
      ? "You've reached today's limit for automatic checks." : "The check service can't be reached right now.";
    button.disabled = false;
    button.textContent = "Analyze this site";
  }
}

async function main() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const url = tab?.url ?? "";
  try {
    const result = await checkUrl(url, { bloom: await loadBloom(BLOOM_URL), lookup });
    show(STATUS[result.verdict](result), hostOf(url));
    $("analyze").hidden = result.verdict !== "safe";
  } catch {
    show(["", "Can't check right now", "Jam's list could not be downloaded. Pages open unchecked until it is."], hostOf(url));
  }
  $("analyze-btn").addEventListener("click", () => runAnalysis(url));
}

main();
