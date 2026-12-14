// Domain suffix sets shared by canonicalization and name scoring.
// Mirrors gap-check/gapcheck/rdap.py so both implementations split names the same way.

export const SECOND_LEVEL_SUFFIXES = new Set([
  "com.tw", "net.tw", "org.tw", "idv.tw", "gov.tw", "edu.tw", "com.cn", "net.cn", "com.hk",
  "co.uk", "co.jp", "com.au", "com.sg", "com.my", "com.br", "co.kr", "com.ph", "com.vn",
]);

// Platforms where every subdomain belongs to a different owner: never flag the parent.
export const SHARED_HOSTING_SUFFIXES = new Set([
  "workers.dev", "pages.dev", "github.io", "vercel.app", "netlify.app", "herokuapp.com",
  "blogspot.com", "firebaseapp.com", "web.app", "azurewebsites.net", "wixsite.com",
  "eu.cc", "us.kg", "eu.org", "pp.ua",
]);

/** Number of trailing labels that form the public suffix (1 or 2). */
export function suffixSize(labels) {
  return SECOND_LEVEL_SUFFIXES.has(labels.slice(-2).join(".")) ? 2 : 1;
}
