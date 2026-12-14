// Daily commitment to the daily-watch flags (roadmap batch F): every flag becomes a leaf of a
// sparse Merkle tree (shared/merkle.js), and the day's root is signed and timestamped so a third
// party can later check "Jam had flagged this domain as this risk type on this date" without Jam
// publishing the flags that are not confirmed yet.
//   key   = H("flag:" ‖ domain ‖ "|" ‖ detected_at)
//   value = H(risk_type ‖ "|" ‖ nonce)
// The random nonce stays private until a proof is published: proofs reveal sibling hashes, and
// without it anyone could hash a list of new domains and find which ones Jam flagged.
// Pure functions only; tools/commit-flags.mjs does the I/O.

import { createHash } from "node:crypto";
import { merkleProof, merkleRoot, sortLeaves, verifyProof } from "../shared/merkle.js";

const DATE = /^\d{4}-\d{2}-\d{2}$/;
const NONCE = /^[0-9a-f]{32}$/;

const hash = (bytes) => new Uint8Array(createHash("sha256").update(bytes).digest());
const text = (s) => new TextEncoder().encode(s);
const hex = (bytes) => Buffer.from(bytes).toString("hex");
const unhex = (s) => new Uint8Array(Buffer.from(s, "hex"));
const normalised = (domain) => String(domain || "").trim().toLowerCase().replace(/\.+$/, "");
const rowId = (r) => `${normalised(r.domain)}|${r.detected_at}`;

export const statementDigest = (statement) => hash(text(statement));
export const flagStatement = ({ day, root, leaves }) => `jam-flags/1|${day}|${root}|${leaves}`;
export const epochStatement = ({ epoch, root }) => `jam-epoch/1|${epoch}|${root}`;

const leafKey = (r) => hash(text(`flag:${normalised(r.domain)}|${r.detected_at}`));
const leafValue = (r) => hash(text(`${r.risk_type}|${r.nonce}`));
const toLeaf = (r) => ({ key: leafKey(r), value: leafValue(r) });
const isValid = (r) => normalised(r.domain) !== "" && DATE.test(r.detected_at || "");

/** Flags not committed yet, with a fresh nonce each (nonce() → 32 hex characters). */
export function newLeafRows(stored, flags, nonce) {
  const seen = new Set(stored.map(rowId));
  const rows = [];
  for (const f of flags.filter(isValid)) {
    if (seen.has(rowId(f))) continue;
    seen.add(rowId(f));
    rows.push({ domain: normalised(f.domain), detected_at: f.detected_at, risk_type: f.risk_type || "", nonce: nonce() });
  }
  return rows;
}

const tree = (rows) => sortLeaves(rows.map(toLeaf));

export const rootHex = (rows) => hex(merkleRoot(hash, tree(rows)));

/** Everything a third party needs to check one flag against a day's root; null when not committed. */
export function proveFlag(rows, domain, detectedAt) {
  const row = rows.find((r) => rowId(r) === rowId({ domain, detected_at: detectedAt }));
  if (!row) return null;
  const { siblings } = merkleProof(hash, tree(rows), leafKey(row));
  return { domain: row.domain, detected_at: row.detected_at, risk_type: row.risk_type, nonce: row.nonce,
    siblings: siblings.map(hex) };
}

export function verifyFlag(root, proof) {
  if (!NONCE.test(proof.nonce || "") || !Array.isArray(proof.siblings)) return false;
  const key = leafKey(proof);
  const value = leafValue(proof);
  return verifyProof(hash, unhex(root), key, value, { siblings: proof.siblings.map(unhex), terminal: { key, value } });
}
