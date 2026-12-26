// Risk labels (whitepaper §5.6) and the automatic verdict for unknown targets.
// Automatic results are capped at SUSPICIOUS: they warn but never block, and they stay
// out of the official list and the Merkle tree until a reviewer approves them.

export const LABELS = [
  [80, "CRITICAL"], [60, "DANGEROUS"], [40, "SUSPICIOUS"], [20, "LOW_RISK"], [0, "NO_KNOWN_RISK"],
];
export const AUTO_CAP = 59; // highest SUSPICIOUS score
export const NEW_DOMAIN_DAYS = 30;

export const labelFor = (score) => LABELS.find(([min]) => score >= min)[1];

const PAGE_SCORES = { phishing: 55, shop_scam: 55, false_ad: 50, gambling: 50, illegal_goods: 50, adult: 45 };
const LINKED_SCORE = 55; // homepage points at a target already in the official list
const KIT_SCORE = 55; // homepage built from the same kit as a listed site

function nameSignal(nameScore, threshold) {
  if (nameScore === null || nameScore === undefined) return null;
  if (nameScore >= threshold) return [50, "name_pattern_strong"];
  return nameScore >= threshold / 2 ? [30, "name_pattern_weak"] : null;
}

/**
 * Combine automatic signals into a capped score.
 * @param {{ nameScore?: number|null, threshold?: number, ageDays?: number|null, page?: [string, string[]]|null,
 *   linkedListed?: string[], kitMatches?: string[] }} s
 * @returns {{ score: number, label: string, reasons: string[] }}
 */
export function autoVerdict({ nameScore = null, threshold = 4.2, ageDays = null, page = null, linkedListed = [],
  kitMatches = [] }) {
  const signals = [nameSignal(nameScore, threshold), page ? [PAGE_SCORES[page[0]] ?? 40, `page_${page[0]}`] : null,
    linkedListed.length ? [LINKED_SCORE, "linked_listed"] : null,
    kitMatches.length ? [KIT_SCORE, "kit_match"] : null].filter(Boolean);
  const base = Math.max(10, ...signals.map(([s]) => s));
  const young = ageDays !== null && ageDays <= NEW_DOMAIN_DAYS;
  const score = Math.min(AUTO_CAP, base + (young && signals.length ? 10 : 0));
  const reasons = [...signals.map(([, r]) => r), ...(young ? ["new_domain"] : [])];
  return { score, label: labelFor(score), reasons };
}
