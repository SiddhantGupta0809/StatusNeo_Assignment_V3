import type { ReliabilityBin } from '@/types';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Table, TableWrap, Td, Th } from '@/components/ui/Table';
import { formatNumber, formatPercent } from '@/lib/format';
import { reliabilityPoints } from './mlFormat';

const SIZE = 320;
const PAD = 36;
const TICKS = [0, 0.25, 0.5, 0.75, 1];

/** Reliability diagram: a perfectly calibrated model lies on the diagonal. Point size = rows in the bin. */
export function ReliabilityChart({ bins, ece, brier }: { bins: ReliabilityBin[]; ece: number; brier: number }) {
  const points = reliabilityPoints(bins, SIZE, PAD);
  const pos = (v: number) => PAD + v * (SIZE - 2 * PAD);
  return (
    <Card>
      <CardHeader><CardTitle>Calibration</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm">Expected calibration error <strong className="tabular-nums">{formatNumber(ece)}</strong> · Brier score <strong className="tabular-nums">{formatNumber(brier)}</strong></p>
        <svg viewBox={`0 0 ${SIZE} ${SIZE}`} role="img" aria-label="Reliability diagram: predicted probability against observed rate, one point per probability bin" className="mx-auto w-full max-w-sm text-foreground">
          {TICKS.map((t) => (
            <g key={t} className="text-muted-foreground">
              <line x1={pos(t)} x2={pos(t)} y1={PAD} y2={SIZE - PAD} stroke="currentColor" strokeOpacity={0.15} />
              <line y1={pos(1 - t)} y2={pos(1 - t)} x1={PAD} x2={SIZE - PAD} stroke="currentColor" strokeOpacity={0.15} />
              <text x={pos(t)} y={SIZE - PAD + 14} textAnchor="middle" fontSize={10} fill="currentColor">{t * 100}%</text>
              <text x={PAD - 6} y={pos(1 - t) + 3} textAnchor="end" fontSize={10} fill="currentColor">{t * 100}%</text>
            </g>
          ))}
          <line x1={PAD} y1={SIZE - PAD} x2={SIZE - PAD} y2={PAD} stroke="currentColor" strokeDasharray="5 4" strokeOpacity={0.6}><title>Perfect calibration</title></line>
          {points.map((p) => (
            <circle key={`${p.x}-${p.y}`} cx={p.x} cy={p.y} r={p.r} className="fill-primary" fillOpacity={0.75} stroke="currentColor" strokeWidth={1}><title>{p.label}</title></circle>
          ))}
          <text x={SIZE / 2} y={SIZE - 4} textAnchor="middle" fontSize={11} fill="currentColor">Mean predicted probability</text>
          <text transform={`translate(10 ${SIZE / 2}) rotate(-90)`} textAnchor="middle" fontSize={11} fill="currentColor">Observed rate</text>
        </svg>
        <p className="text-center text-xs text-muted-foreground">Dashed line = perfectly calibrated. Larger points hold more rows.</p>
        <details className="text-sm">
          <summary className="cursor-pointer font-semibold">Bin table</summary>
          <TableWrap>
            <Table aria-label="Reliability bins">
              <thead><tr><Th>Bin</Th><Th>Rows</Th><Th>Mean predicted</Th><Th>Observed rate</Th></tr></thead>
              <tbody>
                {bins.map((b) => (
                  <tr key={b.lower}>
                    <Td>{b.lower.toFixed(1)} to {b.upper.toFixed(1)}</Td><Td className="tabular-nums">{b.count}</Td>
                    <Td className="tabular-nums">{b.meanPredicted === null ? '—' : formatPercent(b.meanPredicted)}</Td>
                    <Td className="tabular-nums">{b.observedRate === null ? '—' : formatPercent(b.observedRate)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </TableWrap>
        </details>
      </CardContent>
    </Card>
  );
}
