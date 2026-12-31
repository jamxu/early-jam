// Copy the shared modules the browser extension loads into extension/src/shared/.
// Run it (npm run shared) after editing any of these files in shared/.

import { copyFile, mkdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";

export const TARGETS = {
  "extension/src/shared": ["canonical.js", "suffixes.js", "hash.js", "bloom.js", "signedfeed.js", "text.js", "wallet.js",
    "lookalike.js", "brands.json", "popular-domains.json"],
};

async function main() {
  for (const [dir, files] of Object.entries(TARGETS)) {
    await mkdir(dir, { recursive: true });
    await Promise.all(files.map((f) => copyFile(`shared/${f}`, `${dir}/${f}`)));
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main();
