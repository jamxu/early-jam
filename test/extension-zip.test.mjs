import { describe, test } from "node:test";
import assert from "node:assert/strict";

import { zipPath, assertStoreBuild } from "../extension/build.mjs";

describe("store package", () => {
  test("is written to extension/dist with the browser and version in its name", () => {
    assert.match(zipPath("chrome"), /\/extension\/dist\/scam-jammer-chrome-\d+(\.\d+){0,3}\.zip$/);
    assert.match(zipPath("firefox"), /\/extension\/dist\/scam-jammer-firefox-/);
  });

  test("is only made from the production API without a test key", () => {
    assert.throws(() => assertStoreBuild({ api: "http://127.0.0.1:54321/functions/v1" }), /production/);
    assert.throws(() => assertStoreBuild({ api: undefined, key: "/tmp/dev.pem" }), /key/);
  });
});
