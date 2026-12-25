// Render the extension icons (src/icons/icon-{16,32,48,128}.png) from the site's favicon, so the toolbar, the
// extensions page and the store show the same mark as jambrowser.com. Run again after the favicon changes:
//   node extension/store/icons.mjs
// Run it in the main repo: jam-site/ is not exported to early-jam, which ships the rendered PNGs instead.
// Needs Playwright (PLAYWRIGHT_MODULE=/path/to/playwright/index.mjs if it is not resolvable from here).
// The 128 icon keeps a 16 px transparent margin around a 96 px mark, as the Chrome Web Store asks; smaller sizes
// fill the square so the mark stays legible in the toolbar.

import { mkdir, readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const FAVICON = fileURLToPath(new URL("../../jam-site/favicon.svg", import.meta.url));
const OUT = fileURLToPath(new URL("../src/icons/", import.meta.url));
const SIZES = [16, 32, 48, 128];
const STORE_MARGIN = 16;

const margin = (size) => (size === 128 ? STORE_MARGIN : 0);

function page(svg, size) {
  const m = margin(size);
  const src = `data:image/svg+xml;base64,${Buffer.from(svg).toString("base64")}`;
  return `<body style="margin:0;background:transparent"><img src="${src}" style="position:absolute;` +
    `left:${m}px;top:${m}px;width:${size - 2 * m}px;height:${size - 2 * m}px"></body>`;
}

async function render(chromium, svg) {
  const browser = await chromium.launch();
  try {
    for (const size of SIZES) {
      const tab = await browser.newPage({ viewport: { width: size, height: size } });
      await tab.setContent(page(svg, size));
      await tab.screenshot({ path: `${OUT}icon-${size}.png`, omitBackground: true });
      await tab.close();
    }
  } finally {
    await browser.close();
  }
}

async function main() {
  const { chromium } = await import(process.env.PLAYWRIGHT_MODULE ?? "playwright");
  await mkdir(OUT, { recursive: true });
  await render(chromium, await readFile(FAVICON, "utf8"));
  process.stdout.write(`icons in ${OUT}\n`);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main();
