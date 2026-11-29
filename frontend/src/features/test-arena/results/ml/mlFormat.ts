import type { CheckResult, DriftReading, FairnessAttribute, ReliabilityBin } from '@/types';
import type { Tone } from '@/components/ui/Badge';

/** Which value decided a classifier check's verdict, in words. */
export function decidedByText(c: Pick<CheckResult, 'decidedBy' | 'status'>): string {
  if (c.status === 'not_applicable' || c.status === 'error') return '—';
  return c.decidedBy === 'lower' ? 'lower bound' : c.decidedBy === 'upper' ? 'upper bound' : 'value';
}

export const readingTone = (r: DriftReading): Tone => (r === 'stable' ? 'green' : r === 'moderate' ? 'amber' : 'red');

/** Labels to put next to groups: who has the lowest / highest selection rate and true-positive rate (assessed groups only). */
export function groupFlags(attr: FairnessAttribute): Record<string, string[]> {
  const rated = attr.groups.filter((g) => g.assessed && g.selectionRate !== null && g.tpr !== null);
  const flags: Record<string, string[]> = {};
  if (rated.length < 2) return flags;
  const add = (group: string, text: string) => { (flags[group] ??= []).push(text); };
  const by = (key: 'selectionRate' | 'tpr') => [...rated].sort((a, b) => (a[key] as number) - (b[key] as number));
  const sel = by('selectionRate'), tpr = by('tpr');
  add(sel[0].group, 'lowest selection rate'); add(sel[sel.length - 1].group, 'highest selection rate');
  add(tpr[0].group, 'lowest TPR'); add(tpr[tpr.length - 1].group, 'highest TPR');
  return flags;
}

export interface ReliabilityPoint { x: number; y: number; r: number; count: number; label: string }

/** SVG coordinates of the reliability diagram: x = mean predicted, y = observed rate (inverted), radius grows with the bin's row count. Empty bins are left out. */
export function reliabilityPoints(bins: ReliabilityBin[], size: number, pad: number, maxRadius = 14): ReliabilityPoint[] {
  const inner = size - 2 * pad;
  const most = Math.max(1, ...bins.map((b) => b.count));
  return bins.filter((b) => b.count > 0 && b.meanPredicted !== null && b.observedRate !== null).map((b) => ({
    x: pad + (b.meanPredicted as number) * inner,
    y: pad + (1 - (b.observedRate as number)) * inner,
    r: 3 + (maxRadius - 3) * Math.sqrt(b.count / most),
    count: b.count,
    label: `Predicted ${((b.meanPredicted as number) * 100).toFixed(1)}%, observed ${((b.observedRate as number) * 100).toFixed(1)}% (${b.count} rows)`,
  }));
}
