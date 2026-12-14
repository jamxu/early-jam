// Popular domains the linked-target rule never treats as evidence (shared/linked.js).
//   node tools/popular.mjs [tranco.csv] [n]   # writes shared/popular-domains.json from the Tranco top n
// Committed, so every node skips the same domains and reaches the same verdict.

import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { parseTarget, URL_TYPE } from "../shared/canonical.js";

const DEFAULT_N = 10_000;
const OUT = "shared/popular-domains.json";

/** Registrable domains of the first n Tranco rows ("rank,domain"), deduplicated and sorted. */
export function popularDomains(csv, n = DEFAULT_N) {
  const domains = csv.split("\n").slice(0, n).map((line) => parseTarget((line.split(",")[1] ?? "").trim()))
    .filter((p) => !p.error && p.type === URL_TYPE)
    .map((p) => p.lookupKeys.at(-1).slice(7));
  return [...new Set(domains)].sort();
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const [path = "gap-check/out/tranco/top-1m.csv", n = DEFAULT_N] = process.argv.slice(2);
  const domains = popularDomains(readFileSync(path, "utf8"), Number(n));
  writeFileSync(OUT, `${JSON.stringify(domains)}\n`);
  process.stdout.write(`${OUT}: ${domains.length} domains\n`);
}
