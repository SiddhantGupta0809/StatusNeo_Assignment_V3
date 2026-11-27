/** Nearest-rank percentile. `p` is 0-100. Returns 0 for an empty list. */
export function percentile(values: number[], p: number): number {
  if (values.length === 0) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const rank = Math.max(1, Math.ceil((p / 100) * sorted.length));
  return sorted[Math.min(rank, sorted.length) - 1];
}
// NOTE: there is intentionally no `mean`/`average` helper. The app reports p50 and p95 only.
