// Budgets for "no quadratic scan" tests that hold on a loaded CI runner. A fixed limit failed on
// the shared NAS runner (2026-12-01: 2.5 s against 2 s for code that takes 0.1 s locally), so the
// limit grows with a linear baseline measured in the same run. Quadratic work on 1 MB is many
// orders of magnitude slower than the baseline, so the slack does not hide it.
const SLOWDOWN_FACTOR = 50;

export const elapsedMs = (fn) => {
  const start = performance.now();
  fn();
  return performance.now() - start;
};

// The baseline is the quickest of a few runs, so one GC pause or JIT compile cannot widen the budget.
export const fastestMs = (fn, runs = 3) =>
  Math.min(...Array.from({ length: runs }, () => elapsedMs(fn)));

export const budgetMs = (baselineMs, floorMs) => Math.max(floorMs, SLOWDOWN_FACTOR * baselineMs);
