// This repository holds no cryptocurrency code (README). Wallet and contract support lives only in the
// prototype's shared/wallet.js; here that file is a stub with the same exports and no wallet support,
// so the other shared modules can be copied from the prototype unchanged.
import { readFileSync } from "node:fs";
import { describe, test } from "node:test";
import assert from "node:assert/strict";

import { WALLET_SOURCE_NAMES, WALLET_STRONG_SOURCES, maskWallet, parseWallet, walletsInText } from "../shared/wallet.js";
import { parseTarget } from "../shared/canonical.js";

const WALLET_SIGNS = /0x\[|\{40\}|eip155|bip122|\btron\b|\bsolana\b|BASE58|mew-addresses|ofac-sdn|WALLET_CHAINS|WALLET_ADDRESS/i;
const FILES = ["shared/wallet.js", "shared/canonical.js", "shared/linked.js", "shared/mask.js", "shared/listing.js",
  "shared/text.js", "extension/src/shared/wallet.js", "extension/src/shared/canonical.js", "extension/src/shared/text.js"];

describe("no wallet support", () => {
  test("the wallet stub recognises, extracts and masks nothing", () => {
    assert.equal(parseWallet("0x52908400098527886E0F7030069857D2E4169EE7"), null);
    assert.deepEqual(walletsInText("USDT 0xAbC0000000000000000000000000000000000001"), []);
    assert.equal(maskWallet("eip155", "0x09750ad360fdb7a2ee23669c4503c974d86d8694"), null);
    assert.deepEqual(WALLET_STRONG_SOURCES, []);
    assert.deepEqual(WALLET_SOURCE_NAMES, {});
  });

  test("a wallet address is not a lookup target", () => {
    assert.notEqual(parseTarget("0x52908400098527886E0F7030069857D2E4169EE7").type, "WALLET_ADDRESS");
  });

  for (const file of FILES) {
    test(`${file} holds no wallet patterns`, () => {
      assert.doesNotMatch(readFileSync(new URL(`../${file}`, import.meta.url), "utf8"), WALLET_SIGNS);
    });
  }
});
