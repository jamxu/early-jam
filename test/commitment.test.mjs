import { describe, test } from "node:test";
import assert from "node:assert/strict";
import {
  epochStatement, flagStatement, newLeafRows, proveFlag, rootHex, statementDigest, verifyFlag,
} from "../tools/commitment.mjs";

const flag = (domain, detected_at = "2026-12-10", risk_type = "fraud") => ({ domain, detected_at, risk_type });
const stored = (domain, detected_at = "2026-12-10", nonce = "aa".repeat(16), risk_type = "fraud") =>
  ({ domain, detected_at, risk_type, nonce });
let n = 0;
const counter = () => (n++).toString(16).padStart(32, "0");

describe("newLeafRows", () => {
  test("adds only flags not committed yet, each with its own nonce", () => {
    const rows = newLeafRows([stored("a.com")], [flag("a.com"), flag("b.com"), flag("c.com")], counter);
    assert.deepEqual(rows.map((r) => r.domain), ["b.com", "c.com"]);
    assert.notEqual(rows[0].nonce, rows[1].nonce);
  });

  test("the same domain flagged on another day is a separate leaf", () => {
    const rows = newLeafRows([stored("a.com")], [flag("a.com", "2026-12-12")], counter);
    assert.equal(rows.length, 1);
  });

  test("keeps the risk type at flag time, normalises the domain and drops duplicates and bad rows", () => {
    const rows = newLeafRows([], [flag("B.com."), flag("b.com"), flag("", "2026-12-10"), flag("x.com", "12/10")], counter);
    assert.deepEqual(rows.map((r) => [r.domain, r.risk_type]), [["b.com", "fraud"]]);
  });
});

describe("root and proofs", () => {
  const rows = [stored("a.com"), stored("b.com", "2026-12-11", "bb".repeat(16)), stored("c.com", "2026-12-12", "cc".repeat(16), "phishing")];

  test("the root does not depend on row order", () => {
    assert.equal(rootHex(rows), rootHex([...rows].reverse()));
    assert.match(rootHex(rows), /^[0-9a-f]{64}$/);
  });

  test("the nonce changes the root, so leaves cannot be guessed from domain names", () => {
    assert.notEqual(rootHex(rows), rootHex([{ ...rows[0], nonce: "ff".repeat(16) }, ...rows.slice(1)]));
  });

  test("a proof verifies against the root and fails when any field is changed", () => {
    const root = rootHex(rows);
    const proof = proveFlag(rows, "c.com", "2026-12-12");
    assert.equal(proof.risk_type, "phishing");
    assert.equal(verifyFlag(root, proof), true);
    for (const field of ["domain", "detected_at", "risk_type", "nonce"]) {
      assert.equal(verifyFlag(root, { ...proof, [field]: field === "nonce" ? "00".repeat(16) : "x" }), false, field);
    }
  });

  test("no proof for a flag that is not in the tree", () => {
    assert.equal(proveFlag(rows, "zzz.com", "2026-12-12"), null);
  });
});

describe("statements", () => {
  test("flag and epoch statements are fixed text, hashed to a 32-byte digest", () => {
    const text = flagStatement({ day: "2026-12-13", root: "ab".repeat(32), leaves: 3 });
    assert.equal(text, `jam-flags/1|2026-12-13|${"ab".repeat(32)}|3`);
    assert.equal(epochStatement({ epoch: 7, root: "cd".repeat(32) }), `jam-epoch/1|7|${"cd".repeat(32)}`);
    assert.equal(statementDigest(text).length, 32);
  });
});
