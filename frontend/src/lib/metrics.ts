import type { ClassMetrics, ConfusionMatrix } from '@/types';

export interface LabelPair {
  expected: string;
  /** `null` = the model errored and produced no label. */
  predicted: string | null;
}

/** Rows = expected label, columns = predicted label + a final "no prediction (error)" column. */
export function buildConfusionMatrix(labels: string[], pairs: LabelPair[]): ConfusionMatrix {
  const counts = labels.map(() => new Array<number>(labels.length + 1).fill(0));
  for (const { expected, predicted } of pairs) {
    const r = labels.indexOf(expected);
    if (r < 0) continue;
    const c = predicted === null ? labels.length : labels.indexOf(predicted);
    if (c >= 0) counts[r][c]++;
  }
  return { labels, counts };
}

const safeDiv = (a: number, b: number) => (b === 0 ? 0 : a / b);

export function classMetrics(m: ConfusionMatrix): ClassMetrics[] {
  return m.labels.map((label, i) => {
    const tp = m.counts[i][i];
    const support = m.counts[i].reduce((s, v) => s + v, 0); // includes errored (no prediction) cases = misses
    const predicted = m.counts.reduce((s, row) => s + row[i], 0);
    const precision = safeDiv(tp, predicted);
    const recall = safeDiv(tp, support);
    const f1 = safeDiv(2 * precision * recall, precision + recall);
    return { label, precision, recall, f1, support };
  });
}

export function macroAverage(rows: ClassMetrics[], key: 'precision' | 'recall' | 'f1'): number {
  const present = rows.filter((r) => r.support > 0);
  return safeDiv(present.reduce((s, r) => s + r[key], 0), present.length);
}

export function accuracy(m: ConfusionMatrix): number {
  const total = m.counts.reduce((s, row) => s + row.reduce((a, b) => a + b, 0), 0);
  const correct = m.labels.reduce((s, _l, i) => s + m.counts[i][i], 0);
  return safeDiv(correct, total);
}
