// Which list entries count as firm: shared by the linked-target rule (shared/linked.js) and the
// site's result page, so both call the same entries "strongly listed".

// Sources curated per entry; the broad public lists also catch exchanges and link shorteners,
// so an entry only they carry counts once a second source agrees.

import { WALLET_STRONG_SOURCES } from "./wallet.js";

export const STRONG_SOURCES = new Set(["tw165", "jam-review", ...WALLET_STRONG_SOURCES]);
export const MIN_LOOSE_SOURCES = 2;

// Jam's listings of contacts seen on risky sites (tools/linked-list.mjs) derive from another entry's
// listing, so they never count as an independent second source.
const DERIVED_SOURCES = new Set(["jam-linked", "jam-linked-crypto"]);

/** Whether a list entry with these sources is firm enough to count as linked evidence. */
export const isStrongListing = (sources) => {
  const own = sources.filter((s) => !DERIVED_SOURCES.has(s));
  return own.some((s) => STRONG_SOURCES.has(s)) || new Set(own).size >= MIN_LOOSE_SOURCES;
};
