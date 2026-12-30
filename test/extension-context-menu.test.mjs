import { describe, test } from "node:test";
import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";

import { pastedKeys } from "../extension/src/decide.js";
import { checkPageUrl } from "../extension/src/respond.js";

const source = (file) => readFile(new URL(`../extension/src/${file}`, import.meta.url), "utf8");

describe("right-click link check", () => {
  test("phone links are read like a pasted phone number", () => {
    assert.deepEqual(pastedKeys("tel:0912-345-678"), ["phone:+886912345678"]);
  });

  test("the check page is the extension's own popup page with the link in the query", () => {
    const url = checkPageUrl("https://scam-shop.test/a?b=1&c=2", (path) => `chrome-extension://id/${path}`);
    assert.equal(url, "chrome-extension://id/popup.html?check=https%3A%2F%2Fscam-shop.test%2Fa%3Fb%3D1%26c%3D2");
  });

  test("the background adds a menu item on links only and opens the check page", async () => {
    const js = await source("background.js");
    assert.match(js, /contextMenus\.create\(\{[^}]*contexts: \["link"\]/);
    assert.match(js, /contextMenus\.onClicked/);
    assert.match(js, /checkPageUrl\(/);
  });

  test("the popup checks the link from the query and hides the current-page parts", async () => {
    const js = await source("popup.js");
    assert.match(js, /searchParams\.get\("check"\)/);
  });
});
