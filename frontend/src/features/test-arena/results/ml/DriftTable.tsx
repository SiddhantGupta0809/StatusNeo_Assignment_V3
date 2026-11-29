import type { DriftFeature } from '@/types';
import { Badge } from '@/components/ui/Badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { formatNumber, formatPercent } from '@/lib/format';
import { readingTone } from './mlFormat';

/** PSI per input feature and for the model score, most drifted first; open a row to see the training and current share of every bin. */
export function DriftTable({ features, currentName }: { features: DriftFeature[]; currentName: string }) {
  return (
    <Card>
      <CardHeader><CardTitle>Drift: {currentName} against the training data</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <TableWrap>
          <Table aria-label="Population stability index per feature">
            <thead><tr><Th>Feature</Th><Th>PSI</Th><Th>Reading</Th><Th>Before → after, per bin</Th></tr></thead>
            <tbody>
              {features.map((f) => (
                <tr key={f.feature}>
                  <Td className="font-medium">{f.feature}</Td>
                  <Td className="tabular-nums">{formatNumber(f.psi)}</Td>
                  <Td><Badge tone={readingTone(f.reading)}>{f.reading}</Badge></Td>
                  <Td>
                    <details>
                      <summary className="cursor-pointer text-xs text-primary">Show {f.bins.length} bins</summary>
                      <ul className="mt-1 space-y-0.5 text-xs tabular-nums">
                        {f.bins.map((b) => <li key={b.label}><code>{b.label}</code>: {formatPercent(b.reference)} → {formatPercent(b.current)}</li>)}
                      </ul>
                    </details>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </TableWrap>
        <p className="text-xs text-muted-foreground">PSI below 0.10 is stable, 0.10 to 0.25 moderate, above 0.25 significant (conventions, not laws). The check uses the largest PSI.</p>
      </CardContent>
    </Card>
  );
}
