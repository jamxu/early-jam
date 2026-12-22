// Chrome Web Store screenshots (roadmap batch G): extension/store/shots.mjs renders the extension's own pages and
// injected banner and guard in plain pages, in English and Chinese, from a throwaway signed feed.

import { mkdtemp } from "node:fs/promises";
import { tmpdir } from "node:os";
import { describe, test } from "node:test";
import assert from "node:assert/strict";

import { trustedKey } from "../extension/build.mjs";
import { makeFeed } from "../extension/test-feed.mjs";
import { LOCALES, SHOT_SIZE, shotPlan } from "../extension/store/shots.mjs";
import { verifyFeed } from "../shared/signedfeed.js";

describe("store screenshot plan", () => {
  test("the same shots in English and Chinese, at the store's 1280×800", () => {
    assert.deepEqual(LOCALES, ["en", "zh_TW"]);
    assert.deepEqual(SHOT_SIZE, { width: 1280, height: 800 });
    assert.deepEqual(shotPlan().map((s) => s.file), ["1-warning.png", "2-banner-card.png", "3-guard-line.png", "4-popup-send.png"]);
  });

  test("demo sites use the reserved .example name, so no real domain is shown as a scam", () => {
    for (const shot of shotPlan()) assert.match(new URL(shot.site).hostname, /\.example$/, shot.file);
  });
});

describe("test feed", () => {
  test("is signed by a throwaway key the extension can be told to trust", async () => {
    const feed = await makeFeed(await mkdtemp(`${tmpdir()}/jam-feed-`), ["http://a.example/"]);
    const key = trustedKey(feed.publicPem);
    const { epoch } = await verifyFeed(new Uint8Array(feed.bloom), key);
    assert.equal(epoch, "1");
    assert.ok(feed.hashes.length > 0);
  });
});
