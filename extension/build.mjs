// Build the unpacked prototype for each browser: dist/chrome (also loads in Edge) and dist/firefox.
// Not for store upload (Phase 0). The manifest lives here so both builds come from one definition.
//   node extension/build.mjs
//   node extension/build.mjs --api http://127.0.0.1:54321/functions/v1   # local or test API
//   node extension/build.mjs --api … --key ~/jam-dev/jam-signing.pub.pem    # trust a local signing key
//   node extension/build.mjs --zip      # store packages: extension/dist/scam-jammer-<browser>-<version>.zip

import { createHash, createPublicKey } from "node:crypto";
import { cp, readFile, rm, writeFile } from "node:fs/promises";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { BLOOM_MIRROR_URL } from "./src/api.js";
import { SITE_ORIGINS } from "./src/respond.js";

const ROOT = fileURLToPath(new URL(".", import.meta.url));
const PROD_API = "https://gotpajbondtyhqpparjb.supabase.co/functions/v1";
// The site version of the release this build ships in (tools/site-version.mjs set writes it).
const VERSION = (await readFile(new URL("version.txt", import.meta.url), "utf8")).trim();
if (!/^\d+(\.\d+){0,3}$/.test(VERSION)) throw new Error(`extension/version.txt is not a version: ${VERSION}`);
// Rendered from jam-site/favicon.svg by store/icons.mjs.
const ICONS = Object.fromEntries([16, 32, 48, 128].map((n) => [String(n), `icons/icon-${n}.png`]));

/** AMO add-on id (permanent once uploaded). A hash prefix of a site on a possible hit leaves the device, so it is
 * declared as browsing activity; Firefox 140 is the first to ask for that consent at install. */
const FIREFOX_GECKO = {
  id: "scam-jammer@jambrowser.com",
  strict_min_version: "140.0",
  data_collection_permissions: { required: ["browsingActivity"] },
};

/** Manifest V3 for "chrome" or "firefox", allowed to reach only the API and the bloom mirror. Site access for the
 * suspicious-site banner is optional: the popup asks for it, so installing shows no new warning. */
export function manifest(browser, api) {
  const base = {
    // Name and description per language come from src/_locales (English unless the browser is zh-TW).
    manifest_version: 3, name: "__MSG_extName__", version: VERSION, default_locale: "en",
    description: "__MSG_extDescription__",
    permissions: ["webNavigation", "storage", "activeTab", "scripting", "contextMenus"],
    host_permissions: [`${new URL(api).origin}/*`, `${new URL(BLOOM_MIRROR_URL).origin}/*`],
    optional_host_permissions: SITE_ORIGINS,
    icons: ICONS,
    action: { default_title: "__MSG_extName__", default_popup: "popup.html", default_icon: ICONS },
  };
  // Ed25519 in WebCrypto, which checks the bloom signature: Chrome 137, Firefox 129 (140 for the consent below).
  if (browser === "chrome") return { ...base, minimum_chrome_version: "137", background: { service_worker: "background.js", type: "module" } };
  return { ...base, background: { scripts: ["background.js"], type: "module" },
    browser_specific_settings: { gecko: FIREFOX_GECKO } };
}

/** { id, spki } for a public key PEM, as src/key.js holds it (id as in tools/signing.mjs keyId). */
export function trustedKey(publicPem) {
  const der = createPublicKey(publicPem).export({ type: "spki", format: "der" });
  return { id: createHash("sha256").update(der).digest("hex").slice(0, 16), spki: der.toString("base64") };
}

async function trustKey(dir, keyPath) {
  const key = trustedKey(await readFile(keyPath, "utf8"));
  await writeFile(`${dir}/key.js`, `export const JAM_KEY = ${JSON.stringify(key)};\n`);
}

async function pointAt(dir, api) {
  const file = `${dir}/api.js`;
  const source = await readFile(file, "utf8");
  if (!source.includes(PROD_API)) throw new Error("api.js no longer contains the production API base");
  await writeFile(file, source.replace(PROD_API, api));
}

async function buildFor(browser, api, keyPath) {
  const dir = `${ROOT}dist/${browser}`;
  await rm(dir, { recursive: true, force: true });
  await cp(`${ROOT}src`, dir, { recursive: true });
  await writeFile(`${dir}/manifest.json`, `${JSON.stringify(manifest(browser, api), null, 2)}\n`);
  if (api !== PROD_API) await pointAt(dir, api);
  if (keyPath) await trustKey(dir, keyPath);
  return dir;
}

/** The store upload for `browser`, always in extension/dist (npm run extension:zip). */
export const zipPath = (browser) => `${ROOT}dist/scam-jammer-${browser}-${VERSION}.zip`;

/** Store packages must talk to the production API and trust only Jam's published key. */
export function assertStoreBuild({ api, key }) {
  if ((api ?? PROD_API) !== PROD_API) throw new Error("--zip needs the production API");
  if (key) throw new Error("--zip cannot use a test signing key");
}

function zipBuild(browser, dir) {
  const out = zipPath(browser);
  execFileSync("zip", ["-qr", "-X", out, "."], { cwd: dir });
  return out;
}

async function main() {
  const { values } = parseArgs({ options: {
    api: { type: "string", default: PROD_API }, key: { type: "string" }, zip: { type: "boolean", default: false } } });
  if (values.zip) assertStoreBuild(values);
  for (const browser of ["chrome", "firefox"]) {
    const dir = await buildFor(browser, values.api, values.key);
    await rm(zipPath(browser), { force: true });
    process.stdout.write(`${values.zip ? zipBuild(browser, dir) : dir}\n`);
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main();
