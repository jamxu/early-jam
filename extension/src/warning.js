// Warning page. Reads the blocked address and the list entry from its own URL (set by background.js);
// the page is not web-accessible, so other sites cannot open it with forged parameters.

import { allow, hostOf } from "./allow.js";
import { LABEL_TEXT, sourceText } from "./shared/text.js";

const params = new URLSearchParams(location.search);
const target = params.get("u") ?? "";
const isWeb = /^https?:\/\//i.test(target);

// SUSPICIOUS entries come from Jam's own node-confirmed automatic checks, not from a scam list.
const SUSPICIOUS_COPY = { title: "This site looks suspicious", why: ": Jam's automatic checks found signs of a scam." };
const LISTED_COPY = { title: "This site is on a scam list", why: ": it appears on known scam lists." };

function describe() {
  const level = params.get("l");
  const copy = level === "SUSPICIOUS" ? SUSPICIOUS_COPY : LISTED_COPY;
  const label = LABEL_TEXT[level] ?? "Dangerous";
  const sources = (params.get("s") ?? "").split(",").filter(Boolean);
  const listedBy = sources.length ? ` Listed by ${sourceText(sources)}.` : "";
  document.title = `${copy.title} · Jam`;
  document.getElementById("warn-title").textContent = copy.title;
  document.getElementById("host").textContent = hostOf(target) || "Unknown site";
  const why = document.getElementById("why");
  why.append(Object.assign(document.createElement("strong"), { textContent: label }), `${copy.why}${listedBy}`);
}

async function closeTab() {
  const tab = await chrome.tabs.getCurrent();
  await chrome.tabs.remove(tab.id);
}

async function openAnyway() {
  await allow(target);
  location.replace(target);
}

describe();
document.getElementById("leave").addEventListener("click", () => closeTab().catch(() => history.back()));
const proceed = document.getElementById("proceed");
proceed.hidden = !isWeb;
proceed.addEventListener("click", () => openAnyway().catch((e) => console.warn("Jam: open anyway failed", e)));
