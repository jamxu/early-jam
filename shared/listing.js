// Which list entries count as firm: shared by the linked-target rule (shared/linked.js) and the
// site's result page, so both call the same entries "strongly listed".

// Sources curated per entry; the broad public lists also catch exchanges and link shorteners,
// so an entry only they carry counts once a second source agrees.

import { WALLET_STRONG_SOURCES } from "./wallet.js";

export const STRONG_SOURCES = new Set(["tw165", "jam-review", ...WALLET_STRONG_SOURCES]);
export const MIN_LOOSE_SOURCES = 2;

// Outside lists whose upstream stopped updating (decided 2026-12-28, docs/roadmap.md 批次 B). A sample of 200
// entries only they carried: 75% dead, 9% now ordinary sites. From `downgrade` their entries count as at most
// SUSPICIOUS (a banner, never a full-page block); from `delist` they are no longer synced and their entries
// drop out. Both days are announced in advance and not moved.
const STALE_DAYS = { downgrade: "2026-12-29", delist: "2027-03-29" };
export const STALE_SOURCES = {
  "blocklistproject-phishing": { since: "2026-07", ...STALE_DAYS },
  "blocklistproject-fraud": { since: "2026-07", ...STALE_DAYS },
  "blocklistproject-scam": { since: "2026-07", ...STALE_DAYS },
  "phishing-database": { since: "2026-10-02", ...STALE_DAYS },
};

/** "fresh", "downgraded" or "delisted" for a source on a YYYY-MM-DD day. */
export function staleStage(source, day) {
  const stale = STALE_SOURCES[source];
  if (!stale || day < stale.downgrade) return "fresh";
  return day < stale.delist ? "downgraded" : "delisted";
}

// Jam's listings of contacts seen on risky sites (tools/linked-list.mjs) derive from another entry's
// listing, so they never count as an independent second source.
const DERIVED_SOURCES = new Set(["jam-linked", "jam-linked-crypto"]);

/** Whether a list entry with these sources is firm enough to count as linked evidence. */
export const isStrongListing = (sources) => {
  const own = sources.filter((s) => !DERIVED_SOURCES.has(s));
  return own.some((s) => STRONG_SOURCES.has(s)) || new Set(own).size >= MIN_LOOSE_SOURCES;
};
