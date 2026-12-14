// Sparse Merkle tree over 256-bit keys (whitepaper §9.4).
//
// Compact form: an empty subtree is 32 zero bytes, and a subtree holding exactly one leaf is
// that leaf's hash, so building costs about N·log2(N) hashes instead of N·256.
//   leaf  = H(0x00 ‖ key ‖ value)      internal = H(0x01 ‖ left ‖ right)
// The hash function is injected (bytes → 32 bytes, synchronous) so Node, Deno and tests
// can each supply their own.

export const ZERO = new Uint8Array(32);
const LEAF = 0x00;
const NODE = 0x01;

function concat(tag, ...parts) {
  const out = new Uint8Array(1 + parts.reduce((n, p) => n + p.length, 0));
  out[0] = tag;
  let offset = 1;
  for (const p of parts) {
    out.set(p, offset);
    offset += p.length;
  }
  return out;
}

export const leafHash = (hash, key, value) => hash(concat(LEAF, key, value));
export const nodeHash = (hash, left, right) => hash(concat(NODE, left, right));

/** Bit `depth` of a key, most significant bit first. */
export const bitAt = (key, depth) => (key[depth >> 3] >> (7 - (depth & 7))) & 1;

export function compareBytes(a, b) {
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] - b[i];
  return 0;
}

export const equalBytes = (a, b) => a.length === b.length && compareBytes(a, b) === 0;

/** Sort leaves by key and reject duplicates. Leaves are { key, value } with 32-byte arrays. */
export function sortLeaves(leaves) {
  const sorted = [...leaves].sort((a, b) => compareBytes(a.key, b.key));
  for (let i = 1; i < sorted.length; i++) {
    if (equalBytes(sorted[i - 1].key, sorted[i].key)) throw new Error("duplicate key");
  }
  return sorted;
}

/** First index in [lo, hi) whose key has bit `depth` set; keys share the bits above it. */
function splitIndex(sorted, lo, hi, depth) {
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (bitAt(sorted[mid].key, depth)) hi = mid;
    else lo = mid + 1;
  }
  return lo;
}

function subtree(hash, sorted, lo, hi, depth) {
  if (hi - lo === 0) return ZERO;
  if (hi - lo === 1) return leafHash(hash, sorted[lo].key, sorted[lo].value);
  const mid = splitIndex(sorted, lo, hi, depth);
  return nodeHash(hash, subtree(hash, sorted, lo, mid, depth + 1), subtree(hash, sorted, mid, hi, depth + 1));
}

/** Root of the tree. `sorted` must come from sortLeaves. */
export const merkleRoot = (hash, sorted) => subtree(hash, sorted, 0, sorted.length, 0);

/**
 * Proof for `key`, membership or not: sibling hashes from the root down, and the terminal
 * where the path ends (the leaf itself, another leaf sharing the path, or an empty subtree).
 */
export function merkleProof(hash, sorted, key) {
  const siblings = [];
  let [lo, hi, depth] = [0, sorted.length, 0];
  while (hi - lo > 1) {
    const mid = splitIndex(sorted, lo, hi, depth);
    const goRight = bitAt(key, depth) === 1;
    siblings.push(goRight ? subtree(hash, sorted, lo, mid, depth + 1) : subtree(hash, sorted, mid, hi, depth + 1));
    [lo, hi] = goRight ? [mid, hi] : [lo, mid];
    depth += 1;
  }
  const terminal = hi - lo === 1 ? { key: sorted[lo].key, value: sorted[lo].value } : null;
  return { siblings, terminal };
}

function sharesPrefix(a, b, bits) {
  for (let d = 0; d < bits; d++) if (bitAt(a, d) !== bitAt(b, d)) return false;
  return true;
}

function terminalHash(hash, key, value, { siblings, terminal }) {
  if (value !== null) {
    const ok = terminal && equalBytes(terminal.key, key) && equalBytes(terminal.value, value);
    return ok ? leafHash(hash, key, value) : null;
  }
  if (!terminal) return ZERO;
  const ok = !equalBytes(terminal.key, key) && sharesPrefix(terminal.key, key, siblings.length);
  return ok ? leafHash(hash, terminal.key, terminal.value) : null;
}

/** Verify that `key` maps to `value` (or is absent when value is null) under `root`. */
export function verifyProof(hash, root, key, value, proof) {
  let current = terminalHash(hash, key, value, proof);
  if (!current) return false;
  for (let depth = proof.siblings.length - 1; depth >= 0; depth--) {
    const sibling = proof.siblings[depth];
    current = bitAt(key, depth) ? nodeHash(hash, sibling, current) : nodeHash(hash, current, sibling);
  }
  return equalBytes(current, root);
}

/** Canonical leaf value text: H(riskScore|label|status|epoch of last change). */
export const leafValueText = ({ score, label, status, epoch }) => `${score}|${label}|${status}|${epoch}`;
