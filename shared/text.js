// User-facing names for list sources, risk labels and automatic-check reasons, shared by the site's
// link checker and the browser extension so both describe a result the same way.

import { WALLET_SOURCE_NAMES } from "./wallet.js";

export const SOURCE_NAMES = {
  tw165: "Taiwan 165 (NPA)", "jam-review": "JamBrowser review",
  "blocklistproject-phishing": "Block List Project", "blocklistproject-fraud": "Block List Project",
  "blocklistproject-scam": "Block List Project", "phishing-database": "Phishing.Database",
  "polkadot-js": "polkadot-js phishing", "mew-urls": "MyEtherWallet darklist",
  // CERT Polska allows attribution only if it does not suggest partnership or endorsement: name it, nothing more.
  "cert-pl": "CERT Polska", destroylist: "destroylist", "ftc-dnc": "FTC Do Not Call complaints",
  "hkma-fraud": "HKMA fraudulent bank websites", "tw165-invest": "Taiwan 165 investment scam reports (NPA)",
  "jam-auto": "JamBrowser automatic check", "jam-linked": "Shown on a listed risky site",
  ...WALLET_SOURCE_NAMES,
};

export const LABEL_TEXT = {
  CRITICAL: "Critical", DANGEROUS: "Dangerous", SUSPICIOUS: "Suspicious",
  LOW_RISK: "Low risk", NO_KNOWN_RISK: "No signals found",
};

// Page types Jam's rules assign (shared/pagecheck.js), stored as a listing's category.
export const CATEGORY_TEXT = {
  shop_scam: "Scam shop", false_ad: "False health claims", gambling: "Gambling", adult: "Adult",
  gore: "Graphic violence", phishing: "Brand phishing", illegal_goods: "Vapes and heated tobacco",
};

export const REASON_TEXT = {
  name_pattern_strong: "The name looks like known scam domains",
  name_pattern_weak: "The name shares some traits with scam domains",
  new_domain: "Registered in the last 30 days",
  page_shop_scam: "Page looks like a one-page scam shop",
  page_false_ad: "Page makes exaggerated health claims",
  page_gambling: "Page shows gambling content",
  page_adult: "Page shows adult content",
  page_gore: "Page mentions graphic violence",
  page_illegal_goods: "Page sells vapes or heated tobacco, which cannot be sold online in Taiwan",
  page_phishing: "Page imitates a known brand and asks for passwords or card details",
  linked_listed: "Page links to a target already on scam lists",
  kit_match: "Page is built from the same scam kit as a listed site",
};

/** Distinct display names for a list entry's source ids, joined for one line of text. */
export const sourceText = (sources) =>
  [...new Set(sources.map((s) => (Object.hasOwn(SOURCE_NAMES, s) ? SOURCE_NAMES[s] : s)))].join(" · ");
