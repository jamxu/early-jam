// Build the unpacked prototype for each browser: dist/chrome (also loads in Edge) and dist/firefox.
// Not for store upload (Phase 0). The manifest lives here so both builds come from one definition.
//   node extension/build.mjs
//   node extension/build.mjs --api http://127.0.0.1:54321/functions/v1   # local or test API

import { cp, readFile, rm, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const ROOT = fileURLToPath(new URL(".", import.meta.url));
const PROD_API = "https://gotpajbondtyhqpparjb.supabase.co/functions/v1";
const VERSION = "0.1.0";

/** Manifest V3 for "chrome" or "firefox", allowed to reach only the API origin. */
export function manifest(browser, api) {
  const base = {
    manifest_version: 3, name: "Jam (prototype)", version: VERSION,
    description: "Warns before a known scam site opens. Checks run on your device; only hash prefixes are sent.",
    permissions: ["webNavigation", "storage", "activeTab"],
    host_permissions: [`${new URL(api).origin}/*`],
    action: { default_title: "Jam", default_popup: "popup.html" },
  };
  if (browser === "chrome") return { ...base, background: { service_worker: "background.js", type: "module" } };
  return { ...base, background: { scripts: ["background.js"], type: "module" },
    browser_specific_settings: { gecko: { id: "prototype@jambrowser.com", strict_min_version: "128.0" } } };
}

async function pointAt(dir, api) {
  const file = `${dir}/api.js`;
  const source = await readFile(file, "utf8");
  if (!source.includes(PROD_API)) throw new Error("api.js no longer contains the production API base");
  await writeFile(file, source.replace(PROD_API, api));
}

async function buildFor(browser, api) {
  const dir = `${ROOT}dist/${browser}`;
  await rm(dir, { recursive: true, force: true });
  await cp(`${ROOT}src`, dir, { recursive: true });
  await writeFile(`${dir}/manifest.json`, `${JSON.stringify(manifest(browser, api), null, 2)}\n`);
  if (api !== PROD_API) await pointAt(dir, api);
  return dir;
}

async function main() {
  const { values } = parseArgs({ options: { api: { type: "string", default: PROD_API } } });
  for (const browser of ["chrome", "firefox"]) process.stdout.write(`${await buildFor(browser, values.api)}\n`);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main();
