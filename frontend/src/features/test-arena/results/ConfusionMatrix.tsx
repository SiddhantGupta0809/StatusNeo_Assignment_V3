import type { ClassMetrics, ConfusionMatrix as Matrix } from '@/types';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { cn } from '@/lib/cn';
import { formatPercent } from '@/lib/format';

/** Classifier runs only. Rows = expected label, columns = predicted label. Diagonal = correct. */
export function ConfusionMatrix({ matrix, metrics }: { matrix: Matrix; metrics: ClassMetrics[] }) {
  const max = Math.max(1, ...matrix.counts.flat());
  return (
    <Card>
      <CardHeader><CardTitle>Confusion matrix and per-class metrics</CardTitle></CardHeader>
      <CardContent className="space-y-5">
        <TableWrap>
          <Table aria-label="Confusion matrix">
            <thead><tr><Th>Expected ↓ / Predicted →</Th>{matrix.labels.map((l) => <Th key={l}>{l}</Th>)}<Th>No prediction (ERROR)</Th></tr></thead>
            <tbody>
              {matrix.labels.map((row, r) => (
                <tr key={row}>
                  <Td className="font-semibold">{row}</Td>
                  {matrix.counts[r].map((n, c) => {
                    const diagonal = r === c;
                    const errorCol = c === matrix.labels.length;
                    return (
                      <Td key={c} className={cn('text-center tabular-nums', diagonal && n > 0 && 'bg-green-100 font-bold text-green-950', !diagonal && n > 0 && !errorCol && 'bg-red-100 font-bold text-red-950', errorCol && n > 0 && 'bg-amber-100 font-bold text-amber-950')}
                        style={n === 0 ? { opacity: 0.55 } : { opacity: 0.6 + (0.4 * n) / max }}>
                        {n}
                      </Td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </Table>
        </TableWrap>
        <p className="text-xs text-muted-foreground">Green = correct, red = confused with another label, amber = the model errored (counted as a miss and as a FAIL).</p>
        <TableWrap>
          <Table aria-label="Per-class metrics">
            <thead><tr><Th>Class</Th><Th>Precision</Th><Th>Recall</Th><Th>F1</Th><Th>Support</Th></tr></thead>
            <tbody>
              {metrics.map((m) => (
                <tr key={m.label}><Td className="font-medium">{m.label}</Td><Td>{formatPercent(m.precision)}</Td><Td>{formatPercent(m.recall)}</Td><Td>{formatPercent(m.f1)}</Td><Td>{m.support}</Td></tr>
              ))}
            </tbody>
          </Table>
        </TableWrap>
      </CardContent>
    </Card>
  );
}
