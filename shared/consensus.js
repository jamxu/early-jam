// Proof-of-Verification consensus (whitepaper §6.3), as pure functions so the same rules run
// with one node today and a committee later: only POV_PARAMS changes, not the code.

import { sha256Hex } from "./hash.js";

export const POV_PARAMS = {
  tolerance: 15, // SCORE_TOLERANCE: weighted σ at or below this is consensus
  quorum: 1, // Q_min; the whitepaper uses 3 of 5, a single-node trial uses 1
  tierWeight: { browser: 0.3, verification: 1, sentinel: 1.5 },
};

const weightOf = (vote, params) => (params.tierWeight[vote.tier] ?? 0) * (vote.accuracy ?? 1);

function weightedStats(votes, params) {
  const weights = votes.map((v) => weightOf(v, params));
  const total = weights.reduce((a, b) => a + b, 0);
  const mean = votes.reduce((sum, v, i) => sum + v.score * weights[i], 0) / total;
  const variance = votes.reduce((sum, v, i) => sum + weights[i] * (v.score - mean) ** 2, 0) / total;
  return { mean, sigma: Math.sqrt(variance) };
}

/**
 * @param {{ score: number, tier: string, accuracy?: number|null }[]} votes revealed scores
 * @returns {{ status: "NO_QUORUM"|"CONSENSUS"|"DISPUTED", score?: number, sigma?: number, revealed: number }}
 */
export function consensus(votes, params = POV_PARAMS) {
  if (votes.length < params.quorum || votes.length === 0) return { status: "NO_QUORUM", revealed: votes.length };
  const { mean, sigma } = weightedStats(votes, params);
  const status = sigma <= params.tolerance ? "CONSENSUS" : "DISPUTED";
  return { status, score: Math.round(mean), sigma: Math.round(sigma * 100) / 100, revealed: votes.length };
}

/** Commit phase: publish hash(score, salt) before anyone reveals a score. */
export const commitHash = (score, salt) => sha256Hex(`${score}|${salt}`);

const RULES = [
  (r) => (r.includes("name_pattern_strong") ? 10 : r.includes("name_pattern_weak") ? 5 : 0),
  (r) => (r.some((x) => x.startsWith("page_")) ? 10 : 0),
  (r) => (r.includes("new_domain") ? 10 : 0),
  (r) => (r.includes("linked_listed") ? 10 : 0), // appended: earlier positions keep their meaning
  (r) => (r.includes("kit_match") ? 10 : 0),
];

/** ruleResults for the proof (§5.4): one 0-10 score per rule, in a fixed order. */
export const ruleResults = (reasons) => RULES.map((rule) => rule(reasons));
